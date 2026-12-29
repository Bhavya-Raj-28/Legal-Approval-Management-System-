"""
Structured retrieval + grounded answering for the CSCD AI Assistant.

Architecture (efficient for CSCD's relational data — not a vector DB):
  1. Retrieve only records the signed-in user may see (same location / org scope as
     server/chatbot.py — matches Approvals browse visibility).
  2. Rank / filter by question tokens + light semantic synonym expansion
     (approval codes, project names, statuses, document titles, paraphrases).
  3. For document summarize/explain asks: extract text from scoped files
     (server/document_text.py) and include excerpts in the evidence pack.
  4. Serialize a compact evidence pack into the LLM prompt.
  5. Call vLLM (Gemma) via server/ai_provider.py to answer strictly from that evidence.

The model never receives a database connection. Callers pass a live DB connection owned by the
Flask route; this module only runs the scoped SELECTs already used by the read-only chatbot API.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping, Optional, Sequence

from ai_provider import (
    AIProviderAPIError,
    AIProviderConnectionError,
    AIProviderError,
    AIProviderTimeoutError,
    get_chat_provider,
)
from auth import EXECUTIVE
from assignees import (
    approvals_for_user_sql,
    attach_assignees,
    ensure_assignee_schema,
)
from chatbot import (
    MAX_LIST,
    _base_select,
    _public_approval,
    _scope_clause,
)
from chatbot_help import detect_help_intent, format_help_answer, help_should_handle
from locations import ensure_location_schema, projects_location_clause, user_location_ids
from notifications import app_today
from workflow import OPEN_STATUSES, PRE_SUBMISSION_STATUSES, submission_delay_days

APPROVAL_CODE_RE = re.compile(r'\bLGL-\d{4}-\d+\b', re.IGNORECASE)
DOCUMENT_CODE_RE = re.compile(r'\bDOC-\d{4}-\d+\b', re.IGNORECASE)
STATUS_HINTS = {
    'draft': 'Draft',
    'documents pending': 'Documents Pending',
    'ready for submission': 'Ready for Submission',
    'submitted': 'Submitted',
    'under review': 'Under Review',
    'clarification': 'Clarification Required',
    'approved': 'Approved',
    'rejected': 'Rejected',
    'expired': 'Expired',
}
MAX_QUESTION_LEN = 2000
MAX_EVIDENCE_APPROVALS = 25
MAX_STATUS_LIST = MAX_LIST  # status questions return the full filtered set (up to list cap)
MAX_EVIDENCE_PROJECTS = 15
MAX_CARDS_DEFAULT = 8
MAX_DOCUMENT_EVIDENCE = 3
# Keep completions short for lower latency (config may allow much larger).
CHAT_MAX_TOKENS = 640
# Slightly higher when summarizing document excerpts.
CHAT_DOC_MAX_TOKENS = 720

# Light semantic expansion — paraphrases + slang map to shared lemmas for ranking / intent.
SEMANTIC_SYNONYMS: dict[str, frozenset[str]] = {
    'summarize': frozenset({
        'summarize', 'summarise', 'summary', 'summarising', 'summarizing',
        'overview', 'brief', 'outline', 'digest', 'recap', 'tl;dr', 'tldr',
        'gist', 'rundown', 'lowdown', 'scoop',
    }),
    'document': frozenset({
        'document', 'documents', 'doc', 'docs', 'file', 'files', 'pdf',
        'attachment', 'attachments', 'paperwork', 'letter', 'certificate',
        'noc', 'upload', 'uploads', 'paper', 'scan',
    }),
    'explain': frozenset({
        'explain', 'describe', 'clarify', 'interpret', 'what', 'say', 'says',
        'about', 'regarding', 'concerning', 'contents', 'content', 'read',
        'mean', 'means', 'whats', "what's",
    }),
    'pending': frozenset({
        'pending', 'open', 'outstanding', 'incomplete', 'awaiting',
        'stuck', 'hanging', 'leftover', 'todo', 'to-do', 'backlog',
    }),
    'expired': frozenset({
        'expired', 'expiry', 'lapsed', 'elapsed', 'dead', 'lapsed', 'overdue-validity',
    }),
    'renewal': frozenset({
        'renewal', 'renewals', 'renew', 'renewing', 'validity', 'revalidate',
    }),
    'deadline': frozenset({
        'deadline', 'due', 'upcoming', 'soon', 'asap', 'urgent', 'hurry',
    }),
    'assignee': frozenset({
        'assignee', 'assigned', 'executive', 'executives', 'who', 'owner',
        'handling', 'looking', 'after', 'taking', 'care',
    }),
}

# Casual / slang rewrites applied before intent detection (order matters).
_CASUAL_REWRITES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\btl;?dr\b", re.I), 'summarize'),
    (re.compile(r"\bgimme\b|\bgive\s+me\b|\blemme\s+see\b|\blemme\b", re.I), 'show'),
    (re.compile(r"\bwheres?\b|\bwhere's\b", re.I), 'where is'),
    # Only expand slang "whats/what's" — never rewrite the word "what" (breaks "what are …").
    (re.compile(r"\bwhats\b|\bwhat's\b|\bwut\s+is\b|\bwassup\s+with\b|\bsup\s+with\b", re.I), 'what is'),
    (re.compile(r"\bpls\b|\bplz\b|\bpleasee+\b", re.I), 'please'),
    (re.compile(r"\bthx\b|\bthanx\b|\bty\b", re.I), 'thanks'),
    (re.compile(r"\bidk\b", re.I), 'i do not know'),
    (re.compile(r"\bnvm\b", re.I), 'never mind'),
    (re.compile(r"\blowdown\b|\brundown\b|\bgist\b|\bscoop\b", re.I), 'summary'),
    (re.compile(r"\bstuck\s+approvals?\b|\bhanging\s+approvals?\b|\bbacklog\b", re.I), 'pending approvals'),
    (re.compile(r"\bneed\s+eyes?\s+on\b|\bflag\s+(me\s+)?", re.I), 'show'),
    (re.compile(r"\bany\s+update\s+on\b|\bstatus\s+check\s+on\b", re.I), 'what is the status of'),
    (re.compile(r"\bexxpired\b|\bexpireed\b|\bexpiried\b", re.I), 'expired'),
    (re.compile(r"\b(?:prject|porject|projet|proejct|projct|prokect|prjoect|poject)(s?)\b", re.I), r'project\1'),
    (re.compile(r"\b(?:staus|stauts|statsu|satus)\b", re.I), 'status'),
    (re.compile(r"\b(?:aproval|approvl|appoval|approal|apporval)(s?)\b", re.I), r'approval\1'),
    (re.compile(r"\b(?:docuemnts?|documnets?|docments?|documets?)\b", re.I), 'documents'),
    (re.compile(r"\byesz+\b|\byaaa+\b|\byupp+\b", re.I), 'yes'),
    (re.compile(r"\bshow\s+em\b|\blist\s+em\b|\bhit\s+me\b", re.I), 'list them'),
    # Typos: "lis tout he legal executives" → "list out the legal executives"
    (re.compile(r"\blis+\s*tout\b|\blis+\s+out\b", re.I), 'list out'),
    (re.compile(r"\blist\s+out\s+he\b", re.I), 'list out the'),
    (re.compile(r"\bhe\s+legal\s+executives?\b", re.I), 'the legal executives'),
    (re.compile(r"\bsummairse\b|\bsumarize\b|\bsumarise\b|\bsumary\b|\bsummery\b", re.I), 'summarize'),
    (re.compile(r"\bcant\b|\bcan't\b|\bcannot\b", re.I), 'cannot'),
    (re.compile(r"\bwont\b|\bwon't\b", re.I), 'will not'),
    (re.compile(r"\bhow\s+2\b|\bhow2\b", re.I), 'how to'),
    (re.compile(r"\bwhere'?s\s+the\b", re.I), 'where is the'),
    (re.compile(r"\bidk\s+how\b", re.I), 'how do I'),
    (re.compile(r"\blemme\s+know\s+how\b", re.I), 'how do I'),
)

SYSTEM_PROMPT = """You are the Legal Assistant of My Home Group's Legal Approval Management System:
a precise legal-system assistant for statutory approvals, deadlines, renewals and documents.

Facts: use ONLY the EVIDENCE JSON. Never invent records, names, dates, statuses, delays, screens
or file paths. If the asked information is not in the evidence, say exactly that
("**Not available:** <what> is not recorded / not in your visible records") and stop. Never
answer with a different record, field or date in place of the one that was asked for.

Answer the exact question and nothing more:
- Start with a short heading line (### ...) naming the subject.
- Then short pointers ("- **Label:** value"), one fact per pointer. No paragraphs, no
  background explanations, no restating the question, no closing summary or offers.
- Several records: one compact markdown table instead of pointers (max 10 rows), e.g.
  | Approval | Project | Status | Delay | Assigned to |
- Never repeat a fact; a value shown in the heading or table is not repeated in text.

What to include:
- Status questions: the project, the approval (type and code) and its status; add other fields
  only when asked.
- Overdue / delayed approvals: the delay (`submission_delay_days` days past `deadline`) and the
  assigned employees (`assignees`) when present.
- Document questions: the document(s), plus the approval's delay and assigned employees when present.
- Missing assignee: "Unassigned". Missing date: "Not available".

Off-topic or unclear asks (greetings, jokes, general knowledge): one line saying you help with
legal approvals, projects, deadlines and documents, plus 1–2 example questions in **bold**.
Name UI labels in **bold** (e.g. **Change status**). Never change records; explain only.

Document summaries: only from the excerpts — one takeaway line plus up to 4 pointers.
"""

OFF_TOPIC_REPLY = (
    "I can only help with your **legal approvals** — projects, deadlines, documents, and how to use "
    "the app. Please try a different prompt, for example:\n"
    "- **What are my open approvals?**\n"
    "- **What is overdue?**\n"
    "- **How do I submit an approval?**"
)

# Bare chatter / noise that is not a CSCD ask (after slang + follow-up resolution).
_OFF_TOPIC_RE = re.compile(
    r'^(?:'
    r'.{1,2}'
    r'|\d{4,}'
    r'|(?:no|nah|nope|n|y|idk|hmm+|huh+|lol+|haha+|ok(?:ay)?|k|test|hi+|hello|hey+|thanks?|thx|bye)'
    r')[.!?]*$',
    re.I,
)


def _looks_off_topic(question: str) -> bool:
    """True for empty noise / unrelated prompts that should not call the model."""
    q = (question or '').strip()
    if not q:
        return True
    if extract_approval_codes(q) or extract_document_codes(q):
        return False
    if _OFF_TOPIC_RE.match(q):
        return True
    # Long digit-only strings (phone-like) with no CSCD keywords.
    if re.fullmatch(r'\d[\d\s\-()]{4,}', q):
        return True
    return False


def _off_topic_payload(user: Mapping[str, Any]) -> dict[str, Any]:
    return {
        'answer': OFF_TOPIC_REPLY,
        'headline': OFF_TOPIC_REPLY,
        'cards': [],
        'scope': 'organisation' if user.get('role') != EXECUTIVE else 'location',
        'evidence_summary': {'approvals_in_evidence': 0, 'projects_in_evidence': 0, 'off_topic': True},
        'cited_approval_codes': [],
        'read_only': True,
    }


def normalize_casual_question(question: str) -> str:
    """Expand common slang / typos so intent detectors see a clearer question."""
    q = (question or '').strip()
    if not q:
        return q
    for pattern, repl in _CASUAL_REWRITES:
        q = pattern.sub(repl, q)
    # Collapse leftover chatter whitespace.
    q = re.sub(r'\s+', ' ', q).strip()
    return q


def _tokens(question: str) -> list[str]:
    raw = re.findall(r"[A-Za-z0-9][A-Za-z0-9'./-]{1,}", question or '')
    stop = {
        'the', 'and', 'for', 'with', 'from', 'that', 'this', 'what', 'which', 'when',
        'where', 'who', 'how', 'many', 'much', 'any', 'all', 'about', 'please', 'show',
        'list', 'give', 'tell', 'me', 'our', 'my', 'a', 'an', 'of', 'to', 'in', 'on',
        'is', 'are', 'was', 'were', 'be', 'been', 'status', 'approval', 'approvals',
        'project', 'projects',
    }
    out = []
    seen = set()
    for t in raw:
        low = t.lower()
        if low in stop or len(low) < 2:
            continue
        if low not in seen:
            seen.add(low)
            out.append(t)
    return out[:20]


def expand_semantic_lemmas(tokens: Sequence[str]) -> set[str]:
    """Map question tokens onto synonym lemmas for softer semantic matching."""
    lemmas: set[str] = set()
    for token in tokens:
        low = (token or '').lower()
        lemmas.add(low)
        for lemma, group in SEMANTIC_SYNONYMS.items():
            if low in group or low.rstrip('s') in group:
                lemmas.add(lemma)
                lemmas.update(group)
    return lemmas


def extract_approval_codes(question: str) -> list[str]:
    return [m.group(0).upper() for m in APPROVAL_CODE_RE.finditer(question or '')]


def extract_document_codes(question: str) -> list[str]:
    return [m.group(0).upper() for m in DOCUMENT_CODE_RE.finditer(question or '')]


CLOSED_STATUSES = ('Approved', 'Rejected', 'Expired')

# Phrases that mean "not closed yet" — must NOT be read as status=Approved.
_OPEN_INTENT_RE = re.compile(
    r'\b('
    r'pending|'
    r'open|'
    r'yet\s+to\s+be\s+approved|'
    r'not\s+yet\s+approved|'
    r'still\s+to\s+be\s+approved|'
    r'awaiting\s+approval|'
    r'waiting\s+(for\s+)?approval|'
    r'not\s+approved|'
    r'to\s+be\s+approved|'
    r'need(?:s|ing)?\s+approval|'
    r'incomplete|'
    r'in\s+progress|'
    r'action\s+required|'
    r'outstanding|'
    r'stuck|'
    r'hanging|'
    r'backlog|'
    r'to-?dos?'
    r')\b',
    re.I,
)


def detect_open_filter(question: str) -> bool:
    """True for pending/open/yet-to-be-approved style questions (any non-closed status)."""
    q = (question or '').lower()
    # Document-body questions are not open-status asks.
    if detect_document_intent(question):
        return False
    # Explicit single closed status wins (e.g. "expired approvals").
    if re.search(r'\b(expired|rejected)\b', q) and not re.search(r'\b(pending|open|yet\s+to)\b', q):
        return False
    # "documents pending" is a specific status, not the open bucket.
    if re.search(r'\bdocuments\s+pending\b', q):
        return False
    return bool(_OPEN_INTENT_RE.search(q))


_DOC_SUMMARIZE_RE = re.compile(
    r'\b('
    r'summar(?:y|ise|ize|ising|izing)|'
    r'overview|recap|digest|outline|brief\s+me|'
    r'gist|rundown|lowdown|scoop|tl;?dr|'
    r'what\s+does\s+.+\s+say|'
    r'what\s+is\s+(in|inside)\b|'
    r'contents?\s+of|'
    r'read\s+(the\s+)?(document|file|pdf|attachment)|'
    r'explain\s+(the\s+)?(document|file|pdf|attachment|letter|noc|certificate)|'
    r'tell\s+me\s+about\s+(the\s+)?(document|file|pdf|attachment)|'
    r'key\s+points?\s+(in|from|of)|'
    r'walk\s+me\s+through|'
    r'break\s+(it|this)\s+down'
    r')\b',
    re.I,
)

_DOC_NOUN_RE = re.compile(
    r'\b(document|documents|doc|docs|file|files|pdf|attachment|attachments|'
    r'letter|certificate|noc|paperwork|upload|uploads)\b',
    re.I,
)


def detect_document_intent(question: str) -> bool:
    """True when the user asks to summarize / explain document contents (not status=Documents Pending)."""
    q = (question or '').strip()
    if not q:
        return False
    low = q.lower()
    if re.search(r'\bdocuments\s+pending\b', low):
        return False
    if extract_document_codes(q):
        return True
    summarize = bool(_DOC_SUMMARIZE_RE.search(low))
    has_doc_noun = bool(_DOC_NOUN_RE.search(low))
    # "summarize the Fire NOC" / "summary of DOC-…" / "what does this PDF say"
    if summarize and (has_doc_noun or extract_approval_codes(q) or len(_tokens(q)) >= 2):
        return True
    if has_doc_noun and re.search(
        r'\b(summar|overview|contents?|say|about|explain|read|key\s+points?)\b',
        low,
    ):
        return True
    return False


def detect_status_filter(question: str) -> Optional[str]:
    """Detect an explicit workflow status in the question (word-boundary safe)."""
    q = (question or '').lower()
    # Open-bucket phrasing ("yet to be approved") must not match status=Approved.
    if detect_open_filter(question) and not re.search(r'\bdocuments\s+pending\b', q):
        return None
    # Longer / more specific phrases first. Word boundaries so "approvals" ≠ "approved".
    patterns = (
        (r'\bdocuments\s+pending\b', 'Documents Pending'),
        (r'\bready\s+for\s+submission\b', 'Ready for Submission'),
        (r'\bclarification\s+required\b', 'Clarification Required'),
        (r'\bunder\s+review\b', 'Under Review'),
        (r'\bclarifications?\b', 'Clarification Required'),
        (r'\bsubmitted\b', 'Submitted'),
        (r'\brejected\b', 'Rejected'),
        # Common typos: exxpired / expireed / expiried
        (r'\bexp+i+r+e*d\b', 'Expired'),
        # Bare "approved" only when not negated / "yet to be …"
        (r'(?<!be\s)(?<!not\s)(?<!yet\s)\bapproved\b', 'Approved'),
        (r'\bdraft\b', 'Draft'),
    )
    for pattern, status in patterns:
        if re.search(pattern, q):
            return status
    return None


def format_approval_line(item: Mapping[str, Any]) -> str:
    parts = [
        f"{item.get('approval_code')}",
        f"type={item.get('approval_type')}",
        f"status={item.get('current_status')}",
        f"priority={item.get('priority')}",
        f"authority={item.get('authority_short_name') or item.get('authority_name')}",
        f"project={item.get('project_name')} ({item.get('project_code')})",
    ]
    if item.get('location_name'):
        parts.append(f"location={item['location_name']}")
    if item.get('assigned_to_name'):
        parts.append(f"assignee={item['assigned_to_name']}")
    if item.get('official_deadline'):
        parts.append(f"deadline={item['official_deadline']}")
    if item.get('validity_expiry_date'):
        parts.append(f"validity={item['validity_expiry_date']}")
    if item.get('renewal_due_date'):
        parts.append(f"renewal_due={item['renewal_due_date']}")
    if item.get('reference_number'):
        parts.append(f"ref={item['reference_number']}")
    return ' | '.join(str(p) for p in parts)


def _question_wants_overdue(question: str) -> bool:
    """True when the user asks for submission-delayed / overdue approvals (not renewals)."""
    q = (question or '').lower()
    if re.search(r'\brenew', q):
        return False
    return bool(re.search(r'\boverdue\b|\bsubmission\s+delay(?:ed)?\b', q))


def _question_wants_due(question: str) -> bool:
    """True for deadline/renewal 'due soon' questions — not for status=Expired lookups."""
    q = (question or '').lower()
    if re.search(r'\bexpired\b', q):
        return False
    return any(w in q for w in (
        'due', 'deadline', 'renew', 'overdue', 'upcoming', 'attention', 'urgent',
        'need my', 'needs my', 'needs attention', 'need attention',
        'submission delay', 'submission delayed',
    ))


def _is_submission_overdue(item: Mapping[str, Any], today) -> bool:
    """Match Deadlines → Submission Delayed (unfiled past official deadline)."""
    return submission_delay_days(item, today) is not None


def _question_wants_mine(question: str) -> bool:
    """True when the user asks about their own workload (my / assigned to me / need my attention)."""
    q = (question or '').lower()
    if re.search(
        r'\b('
        r'my\s+(own\s+)?(approvals?|work|cases?|queue|stuff|items?|tasks?|deadlines?|renewals?)|'
        r'(need|needs|needing)\s+my\s+attention|'
        r'(assigned|assigned\s+to)\s+me|'
        r'i\s+(own|handle|have)|'
        r'for\s+me\b|'
        r'\bmine\b'
        r')\b',
        q,
    ):
        return True
    # "what needs attention" from an executive usually means their desk — catch with "attention"
    # only when paired with first-person cues already covered, or bare "attention" + due intent.
    if re.search(r'\b(my|me|mine)\b', q) and re.search(r'\b(attention|urgent|due|pending|open)\b', q):
        return True
    return False


def _question_wants_renewal(question: str) -> bool:
    q = (question or '').lower()
    return bool(re.search(r'\brenew', q))


def _user_is_on_approval(item: Mapping[str, Any], user_id: int) -> bool:
    """True when user_id is primary assignee or in assignees / assigned_to_ids."""
    if user_id is None:
        return False
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    if item.get('assigned_to_id') == uid:
        return True
    ids = item.get('assigned_to_ids') or []
    if uid in ids:
        return True
    for person in item.get('assignees') or []:
        if isinstance(person, Mapping) and person.get('id') == uid:
            return True
    return False


def _is_due_item(item: Mapping[str, Any], today, *, within_days: int = 90) -> bool:
    if item.get('preparation_should_begin'):
        return True
    from datetime import date as date_cls
    for field in ('official_deadline', 'renewal_due_date', 'validity_expiry_date'):
        raw = item.get(field)
        if not raw:
            continue
        try:
            d = date_cls.fromisoformat(str(raw)[:10])
        except ValueError:
            continue
        days = (d - today).days
        if days <= within_days:
            return True
    return False


def _needs_renewal(item: Mapping[str, Any], today) -> bool:
    """True when the approval is expired or has an actionable renewal / validity date."""
    status = item.get('current_status') or ''
    if status == 'Expired':
        return True
    if status == 'Rejected':
        return False
    if item.get('preparation_should_begin'):
        return True
    from datetime import date as date_cls
    for field in ('renewal_due_date', 'validity_expiry_date'):
        try:
            d = date_cls.fromisoformat(str(item.get(field))[:10])
        except (TypeError, ValueError):
            continue
        if (d - today).days <= 120:
            return True
    return False


_FOLLOW_UP_RE = re.compile(
    r'^(yes+|yeah|yep|yup|ok|okay|sure|please|do\s+it|go\s+ahead|'
    r'list(\s+them)?|show(\s+them)?|show\s+me|'
    r'yesz|yss|ya+)\s*[.!]?\s*$',
    re.I,
)


def _question_wants_detail(question: str) -> bool:
    """True when the user asks to list / open / detail the records (not a count-only ask)."""
    q = (question or '').lower().strip()
    if extract_approval_codes(question):
        return True
    if _FOLLOW_UP_RE.match(q):
        return True
    return bool(re.search(
        r'\b('
        r'list|lists|listing|detail|details|detailed|full|complete|'
        r'show\s+(me\s+)?(all|them|those|the\s+records?|the\s+approvals?)|'
        r'which\s+ones?|what\s+are\s+they|'
        r'give\s+me\s+(the\s+)?(list|records?|approvals?|details?)|'
        r'codes?|records?\s+to\s+open|actionable'
        r')\b',
        q,
    ))


def resolve_follow_up(question: str, history: Optional[Sequence[Mapping[str, Any]]] = None) -> str:
    """Turn short follow-ups (yes / list them) into a concrete question using prior user turns."""
    q = (question or '').strip()
    if not q:
        return q
    hist = list(history or [])
    # Affirmative / list follow-up → re-ask prior intent with an explicit list request.
    if _FOLLOW_UP_RE.match(q) or (
        _question_wants_detail(q) and len(q) <= 40 and not extract_approval_codes(q)
        and not detect_status_filter(q) and not detect_open_filter(q)
        and not _project_query_terms(q, _tokens(q))
    ):
        prior = None
        for turn in reversed(hist):
            if (turn.get('role') or '') != 'user':
                continue
            text = (turn.get('text') or turn.get('content') or '').strip()
            if not text or _FOLLOW_UP_RE.match(text):
                continue
            prior = text
            break
        if prior:
            if _FOLLOW_UP_RE.match(q):
                return f'list them — {prior}'
            return f'{prior} — list them'
    return q


def _short_card_summary(
    label: str,
    count: int,
    *,
    empty_hint: str = '',
    with_detail_hint: bool = True,
) -> str:
    """Friendly brief — count header; UI dropdown holds the record cards."""
    if count <= 0:
        return empty_hint or f"**0** {label} in your visible records."
    line = f"**{count}** {label}."
    if with_detail_hint:
        line += " Reply **list them** (or **yes**) to open the records."
    return line


# ---- Compact record answers: a heading, then pointers (one record) or a table (several) ----
TABLE_ROW_LIMIT = 10
NOT_AVAILABLE = 'Not available'


def _key_date(item: Mapping[str, Any], today, *, renewal: bool = False):
    """(label, date, days from today) of the one date that matters for this approval, or None."""
    from datetime import date as date_cls
    status = item.get('current_status') or ''
    if status == 'Expired':
        fields = (('validity_expiry_date', 'Expired'),)
    elif renewal:
        fields = (('renewal_due_date', 'Renewal due'), ('validity_expiry_date', 'Valid until'))
    elif status == 'Approved':
        fields = (('validity_expiry_date', 'Valid until'), ('renewal_due_date', 'Renewal due'))
    elif status in CLOSED_STATUSES:
        fields = ()
    else:
        fields = (('official_deadline', 'Deadline'),)
    for key, label in fields:
        try:
            d = date_cls.fromisoformat(str(item.get(key))[:10])
        except (TypeError, ValueError):
            continue
        return label, d, (d - today).days
    return None


def _delay_text(item: Mapping[str, Any], today) -> Optional[str]:
    """'6 days overdue (deadline 23 Dec 2026)' when the submission is late, else None."""
    delay = submission_delay_days(item, today)
    if delay is None:
        return None
    day = _fmt_day(item.get('official_deadline'))
    return f"{delay} day{'' if delay == 1 else 's'} overdue" + (f" (deadline {day})" if day else '')


def _date_text(item: Mapping[str, Any], today, *, renewal: bool = False) -> str:
    delay = _delay_text(item, today)
    if delay:
        return delay
    key = _key_date(item, today, renewal=renewal)
    if not key:
        return NOT_AVAILABLE
    label, d, days = key
    when = 'today' if days == 0 else (f'in {days}d' if days > 0 else f'{-days}d ago')
    return f"{label} {d.strftime('%d %b %Y')} ({when})"


def _urgency(item: Mapping[str, Any], today, *, renewal: bool = False) -> int:
    delay = submission_delay_days(item, today)
    if delay is not None:
        return -delay
    key = _key_date(item, today, renewal=renewal)
    return key[2] if key else 10 ** 6


def _assigned_text(item: Mapping[str, Any]) -> str:
    names = _assignee_names(item)
    return ', '.join(names) if names else 'Unassigned'


def _approval_label(item: Mapping[str, Any]) -> str:
    code = item.get('approval_code')
    return f"{item.get('approval_type') or 'Approval'}" + (f" ({code})" if code else '')


def _cell(value) -> str:
    text = str(value if value not in (None, '') else NOT_AVAILABLE)
    return text.replace('|', '/').replace('\n', ' ').strip()


def _markdown_table(rows: Sequence[Any], columns: Sequence[tuple], *, limit: int = TABLE_ROW_LIMIT) -> str:
    """Compact markdown table; `columns` are (header, value function) pairs."""
    lines = ['| ' + ' | '.join(h for h, _ in columns) + ' |', '|' + '---|' * len(columns)]
    for row in rows[:limit]:
        lines.append('| ' + ' | '.join(_cell(fn(row)) for _, fn in columns) + ' |')
    if len(rows) > limit:
        lines.append(f"+{len(rows) - limit} more — narrow the question by project or status to see them.")
    return '\n'.join(lines)


def _records_answer(
    title: str,
    items: Sequence[Mapping[str, Any]],
    today,
    *,
    empty: str,
    project_label: Optional[str] = None,
    show_status: bool = True,
    renewal: bool = False,
    date_header: str = 'Key date / delay',
) -> str:
    """'### Overdue approvals (3)' + pointers for one record or a compact table for several."""
    if not items:
        return empty
    items = sorted(items, key=lambda a: _urgency(a, today, renewal=renewal))
    projects = {(a.get('project_name') or '') for a in items}
    if not project_label and len(projects) == 1:
        project_label = next(iter(projects)) or None
    heading = f"### {title} ({len(items)})" + (f" — {project_label}" if project_label else '')
    if len(items) == 1:
        a = items[0]
        points = [heading, f"- **Approval:** {_approval_label(a)}"]
        if show_status:
            points.append(f"- **Status:** {a.get('current_status') or NOT_AVAILABLE}")
        points.append(f"- **{date_header}:** {_date_text(a, today, renewal=renewal)}")
        points.append(f"- **Assigned to:** {_assigned_text(a)}")
        return '\n'.join(points)
    columns = [('Approval', _approval_label)]
    if not project_label:
        columns.append(('Project', lambda a: a.get('project_name')))
    if show_status:
        columns.append(('Status', lambda a: a.get('current_status')))
    columns.append((date_header, lambda a: _date_text(a, today, renewal=renewal)))
    columns.append(('Assigned to', _assigned_text))
    return heading + '\n' + _markdown_table(items, columns)


def _assignee_names(item: Mapping[str, Any]) -> list[str]:
    """Distinct people assigned to an approval (never treat comma-joined labels as one person)."""
    names = []
    seen = set()

    def add(name: str):
        name = (name or '').strip()
        if not name or ',' in name:
            return
        key = name.lower()
        if key not in seen:
            seen.add(key)
            names.append(name)

    people = item.get('assignees') or []
    if people and isinstance(people[0], Mapping):
        for person in people:
            add(person.get('name') or '')
        if names:
            return names
    primary = (item.get('assigned_to_name') or '').strip()
    if primary and ',' in primary:
        for part in primary.split(','):
            add(part)
    else:
        add(primary)
    return names


def _deterministic_assignee_answer(
    approvals: Sequence[Mapping[str, Any]],
    *,
    project_label: Optional[str] = None,
) -> str:
    """Short 'who is assigned' answer — names only (no approval-code dump)."""
    names = sorted({
        name for item in approvals for name in _assignee_names(item)
    }, key=str.lower)
    scope = f" — {project_label}" if project_label else ''
    if not names:
        return f"### Assigned employees{scope}\n- **Not available:** nobody is assigned."
    lines = [f"### Legal Executives assigned{scope} ({len(names)})"]
    for name in names:
        lines.append(f"- **{name}**")
    return '\n'.join(lines)


_EXEC_PEOPLE_RE = re.compile(
    r'\b(legal\s+executives?|executives?|legal\s+team|team\s+roster|staff\s+roster)\b',
    re.I,
)
_ROSTER_ASK_RE = re.compile(
    r'\b(who\s+are|who\s+is|list|show|name|names|directory|roster|team)\b',
    re.I,
)
_WORKLOAD_ASK_RE = re.compile(
    r'\b('
    r'distribution(\s+of\s+work)?|'
    r'work\s*loads?|'
    r'case\s*loads?|'
    r'share\s+of\s+work|'
    r'split\s+of\s+work|'
    r'how\s+work\s+is\s+(split|shared|distributed)|'
    r'how\s+many\s+(open\s+)?(approvals?|items?|cases?).{0,48}\b(each|per)\b|'
    r'\b(per|each)\s+(executive|person|assignee|member)|'
    r'busiest|'
    r'most\s+(open|pending|approvals?)|'
    r'open\s+counts?'
    r')\b',
    re.I,
)
_ASSIGNMENT_SCOPED_RE = re.compile(
    r'\b(assigned|assignee|assignees|taking\s+care|responsible|handling|project\s+\w+)\b',
    re.I,
)


def _question_wants_workload(question: str) -> bool:
    """True for team workload / distribution-of-work asks (people + counts, not approval cards)."""
    q = (question or '').lower()
    if not _WORKLOAD_ASK_RE.search(q):
        return False
    # Prefer people/team framing; bare "workload" / "distribution of work" still counts.
    if _EXEC_PEOPLE_RE.search(q) or re.search(r'\b(team|assignees?|staff|people)\b', q):
        return True
    return bool(re.search(r'\b(workload|work\s*load|distribution\s+of\s+work|caseload|case\s*load)\b', q))


def _question_wants_executive_roster(question: str) -> bool:
    """True for directory asks ('who/list/show the legal executives'), not project assignment asks."""
    q = (question or '').lower()
    # Workload questions get a richer people+counts answer elsewhere.
    if _question_wants_workload(q):
        return False
    if not _EXEC_PEOPLE_RE.search(q):
        return False
    # "list/show/who are the legal executives" — not only "who".
    if not (_ROSTER_ASK_RE.search(q) or re.search(r'\blegal\s+executives?\b', q)):
        return False
    # Assignment / project framing → assignee answer, not plain roster.
    if _ASSIGNMENT_SCOPED_RE.search(q):
        return False
    return True


def _list_legal_executives(conn, user: Mapping[str, Any]) -> str:
    """Active Legal Executive directory for the user's locations — names only."""
    ensure_location_schema(conn)
    allowed = user_location_ids(conn, user.get('id'), user.get('role'))
    rows = conn.execute(
        """SELECT id, name FROM users
           WHERE role = 'Legal Executive' AND COALESCE(active, 1) = 1
           ORDER BY name COLLATE NOCASE"""
    ).fetchall()
    names = [(r['name'] or '').strip() for r in rows
             if (r['name'] or '').strip() and user_location_ids(conn, r['id'], apply_city=False) & allowed]
    if not names:
        return "There are no active Legal Executives in your location."
    lines = [f"**{len(names)}** Legal Executive(s):"]
    for name in names:
        lines.append(f"- **{name}**")
    return '\n'.join(lines)


def _list_executive_workload(conn, user: Mapping[str, Any]) -> str:
    """Active Legal Executives with open-approval counts (no approval-card dump)."""
    ensure_assignee_schema(conn)
    role = user.get('role')
    user_id = user.get('id')
    open_in = ', '.join('?' for _ in OPEN_STATUSES)
    open_params = list(OPEN_STATUSES)

    assign_match = (
        "(a.assigned_to_id = u.id OR EXISTS ("
        "SELECT 1 FROM approval_assignees aa "
        "WHERE aa.approval_id = a.id AND aa.user_id = u.id))"
    )

    # Executives only see their own open load (same rule as overview team workload).
    if role == EXECUTIVE:
        row = conn.execute(
            f"""SELECT u.name,
                       COUNT(DISTINCT a.id) AS open_count
                FROM users u
                LEFT JOIN approvals a ON a.current_status IN ({open_in})
                     AND {assign_match}
                WHERE u.id = ?
                GROUP BY u.id""",
            (*open_params, user_id),
        ).fetchone()
        name = ((row['name'] if row else None) or user.get('name') or 'You').strip()
        count = int((row['open_count'] if row else 0) or 0)
        return (
            f"Your open workload: **{name}** — **{count}** open approval(s).\n"
            "Team-wide distribution is available to Legal Managers."
        )

    ensure_location_schema(conn)
    allowed = user_location_ids(conn, user_id, role)
    if not allowed:
        return "You are not assigned to any location yet, so there is no team workload to show."
    loc_ph = ','.join('?' * len(allowed))
    loc_a = (f" AND EXISTS (SELECT 1 FROM projects _lp WHERE _lp.id = a.project_id "
             f"AND _lp.location_id IN ({loc_ph}))")
    team_ids = [r['id'] for r in conn.execute(
        "SELECT id FROM users WHERE role = 'Legal Executive' AND COALESCE(active, 1) = 1").fetchall()
        if user_location_ids(conn, r['id'], apply_city=False) & allowed]
    if not team_ids:
        return "There are no active Legal Executives in your location."
    rows = conn.execute(
        f"""SELECT u.name,
                   COUNT(DISTINCT a.id) AS open_count
            FROM users u
            LEFT JOIN approvals a ON a.current_status IN ({open_in})
                 AND {assign_match}{loc_a}
            WHERE u.id IN ({','.join('?' * len(team_ids))})
            GROUP BY u.id
            ORDER BY open_count DESC, u.name COLLATE NOCASE""",
        (*open_params, *allowed, *team_ids),
    ).fetchall()
    lines = [
        f"**{len(rows)}** Legal Executive(s) by open workload "
        f"(open = not Approved / Rejected / Expired):"
    ]
    for row in rows:
        name = (row['name'] or '').strip() or 'Unknown'
        count = int(row['open_count'] or 0)
        lines.append(f"- **{name}** — **{count}** open")
    unassigned = conn.execute(
        f"""SELECT COUNT(*) AS n FROM approvals a
            WHERE a.current_status IN ({open_in})
              AND NOT EXISTS (
                  SELECT 1 FROM approval_assignees aa WHERE aa.approval_id = a.id
              )
              AND a.assigned_to_id IS NULL{loc_a}""",
        (*open_params, *allowed),
    ).fetchone()
    n_un = int((unassigned['n'] if unassigned else 0) or 0)
    if n_un:
        lines.append(f"- **Unassigned** — **{n_un}** open")
    return '\n'.join(lines)


_NON_PROJECT_TOKENS = frozenset({
    'due', 'open', 'pending', 'deadline', 'renewal', 'status', 'expired', 'approved',
    'rejected', 'submitted', 'draft', 'clarification', 'clarifications', 'review',
    'overall', 'visible', 'records', 'record', 'list', 'show', 'need', 'needs',
    'attention', 'urgent', 'overdue', 'upcoming', 'validity', 'expiry',
    'who', 'whose', 'whom', 'legal', 'executive', 'executives', 'assignee', 'assignees',
    'assigned', 'taking', 'care', 'responsible', 'handling', 'handle', 'working',
    'distribution', 'workload', 'caseload', 'roster', 'directory', 'team', 'based',
    'their', 'work', 'each', 'per', 'busiest',
})


def _question_wants_assignees(question: str) -> bool:
    """True for assignment-scoped who-questions (not the plain executive directory)."""
    if _question_wants_executive_roster(question) or _question_wants_workload(question):
        return False
    q = (question or '').lower()
    return bool(re.search(
        r'\b(who|whose|whom|assignee|assignees|assigned|'
        r'taking\s+care|responsible|handling)\b',
        q,
    )) or bool(
        re.search(r'\bexecutives?\b', q)
        and re.search(r'\b(project|approval|approvals)\b', q)
    )


_PROJECT_CAPTURE_STOP = frozenset({
    'that', 'which', 'with', 'from', 'for', 'in', 'on', 'to', 'a', 'an', 'the', 'my', 'our',
    'need', 'needs', 'due', 'all', 'any', 'open', 'these', 'those', 'their', 'its',
})


def _project_query_terms(question: str, tokens: Sequence[str]) -> list[str]:
    """Extract project name hints from explicit 'project <name>' phrases only.

    Free tokens are NOT treated as project filters (words like 'every' / 'including'
    were wiping evidence). Bare names such as 'Avatar' still match via text search.
    """
    del tokens  # reserved for callers; not used as project filters
    terms = []
    # Ignore filler captures ("projects that need…").
    m = re.search(r'\bprojects?\s+([a-z0-9][\w\'./-]*)', question or '', re.I)
    if m:
        captured = m.group(1)
        if captured.lower() not in _PROJECT_CAPTURE_STOP and captured.lower() not in _NON_PROJECT_TOKENS:
            terms.append(captured)
            terms.append(f"project {captured}")
    # de-dupe preserving order
    out, seen = [], set()
    for t in terms:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out


def _project_exact_match(name: str, code: str, terms: Sequence[str]) -> bool:
    """True when a term equals the project name / code (or 'project X' == name)."""
    name_l = (name or '').lower().strip()
    code_l = (code or '').lower().strip()
    for term in terms:
        t = (term or '').lower().strip()
        if not t:
            continue
        if name_l == t or code_l == t:
            return True
        if name_l == f'project {t}' or t == f'project {name_l}':
            return True
    return False


def _project_matches(name: str, code: str, terms: Sequence[str]) -> bool:
    if _project_exact_match(name, code, terms):
        return True
    blob = f'{name or ""} {code or ""}'.lower()
    name_l = (name or '').lower().strip()
    for term in terms:
        t = (term or '').lower().strip()
        if not t:
            continue
        if len(t) == 1:
            # "project b" → exact word "b" only (never prefix of "Bhooja")
            words = [w for w in re.split(r'[^a-z0-9]+', name_l) if w]
            if t in words:
                return True
            continue
        if len(t) < 3:
            continue
        if t in blob:
            return True
    return False


def _filter_by_project(
    items: Sequence[Mapping[str, Any]],
    terms: Sequence[str],
    *,
    name_key: str = 'project_name',
    code_key: str = 'project_code',
) -> list:
    """Prefer exact project hits (Project B) over loose substring hits (Bhooja)."""
    if not terms:
        return list(items)
    exact = [
        a for a in items
        if _project_exact_match(a.get(name_key) or '', a.get(code_key) or '', terms)
    ]
    if exact:
        return exact
    return [
        a for a in items
        if _project_matches(a.get(name_key) or '', a.get(code_key) or '', terms)
    ]


def score_approval(
    item: Mapping[str, Any],
    tokens: Sequence[str],
    codes: Sequence[str],
    *,
    want_due: bool = False,
    project_terms: Optional[Sequence[str]] = None,
) -> int:
    blob = ' '.join(
        str(item.get(k) or '') for k in (
            'approval_code', 'approval_type', 'current_status', 'authority_name',
            'authority_short_name', 'project_name', 'project_code', 'location_name',
            'assigned_to_name', 'reference_number', 'remarks',
        )
    ).lower()
    score = 0
    for code in codes:
        if code.lower() in blob:
            score += 100
    if project_terms and _project_matches(
            item.get('project_name') or '', item.get('project_code') or '', project_terms):
        score += 40
    for tok in tokens:
        if tok.lower() in blob:
            score += 5
    status = (item.get('current_status') or '')
    if status in ('Clarification Required', 'Under Review', 'Submitted'):
        score += 1
    if item.get('preparation_should_begin'):
        score += 8 if want_due else 2
    if want_due:
        today = app_today()
        for field, weight in (('official_deadline', 12), ('renewal_due_date', 14), ('validity_expiry_date', 10)):
            raw = item.get(field)
            if not raw:
                continue
            try:
                from datetime import date as date_cls
                d = date_cls.fromisoformat(str(raw)[:10])
                days = (d - today).days
                if days < 0:
                    score += weight + 5
                elif days <= 30:
                    score += weight + max(0, 8 - days // 4)
                elif days <= 90:
                    score += weight // 2
            except ValueError:
                pass
    return score


def approval_card(item: Mapping[str, Any]) -> dict[str, Any]:
    """Compact card payload for the chat UI (scannable, not prose)."""
    assignees = _assignee_names(item)
    return {
        'id': item.get('id'),
        'code': item.get('approval_code'),
        'type': item.get('approval_type'),
        'status': item.get('current_status'),
        'priority': item.get('priority'),
        'authority': item.get('authority_short_name') or item.get('authority_name'),
        'project': item.get('project_name'),
        'project_code': item.get('project_code'),
        'assignee': assignees[0] if assignees else (item.get('assigned_to_name') or None),
        'assignees': assignees,
        'deadline': item.get('official_deadline'),
        'validity': item.get('validity_expiry_date'),
        'renewal_due': item.get('renewal_due_date'),
        'preparation_should_begin': bool(item.get('preparation_should_begin')),
    }


def _score_document_row(
    row: Mapping[str, Any],
    *,
    doc_codes: Sequence[str],
    approval_codes: Sequence[str],
    tokens: Sequence[str],
    lemmas: set[str],
) -> int:
    score = 0
    code = (row.get('document_code') or '').upper()
    title = (row.get('title') or '').lower()
    category = (row.get('category') or '').lower()
    approval = (row.get('approval_code') or '').upper()
    project = (row.get('project_name') or '').lower()
    blob = f"{title} {category} {project} {(row.get('authority_name') or '').lower()}"

    if code and code in {c.upper() for c in doc_codes}:
        score += 100
    if approval and approval in {c.upper() for c in approval_codes}:
        score += 40
    for token in tokens:
        low = token.lower()
        if low in SEMANTIC_SYNONYMS.get('document', ()) or low in SEMANTIC_SYNONYMS.get('summarize', ()):
            continue
        if len(low) >= 3 and low in blob:
            score += 8
        if low in title.split():
            score += 6
    # Soft semantic boost when title shares lemmas with the ask (e.g. noc / certificate).
    title_tokens = set(re.findall(r'[a-z0-9]+', title))
    overlap = title_tokens & {x for x in lemmas if len(x) >= 3}
    score += min(12, 3 * len(overlap))
    return score


def retrieve_document_evidence(
    conn,
    user: Mapping[str, Any],
    question: str,
    *,
    limit: int = MAX_DOCUMENT_EVIDENCE,
) -> list[dict[str, Any]]:
    """Scoped documents with on-demand text extracts for summarization."""
    from document_text import document_excerpt_for_prompt, extract_document_text

    ensure_location_schema(conn)
    user_id, role = user['id'], user['role']
    loc_sql, loc_params = projects_location_clause(conn, user_id, role, alias='p')
    doc_codes = extract_document_codes(question)
    approval_codes = extract_approval_codes(question)
    tokens = _tokens(question)
    lemmas = expand_semantic_lemmas(tokens)

    sql = f"""
        SELECT
            d.id, d.document_code, d.title, d.category, d.document_type, d.file_path,
            d.verification_status, d.authority_name, d.uploaded_by, d.upload_date,
            d.project_id, d.approval_id,
            p.name as project_name, p.code as project_code,
            a.approval_code, a.approval_type
        FROM documents d
        JOIN projects p ON d.project_id = p.id
        LEFT JOIN approvals a ON d.approval_id = a.id
        WHERE 1=1
        {loc_sql}
    """
    params: list[Any] = list(loc_params)
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    if not rows:
        return []

    ranked = sorted(
        rows,
        key=lambda r: (
            -_score_document_row(
                r,
                doc_codes=doc_codes,
                approval_codes=approval_codes,
                tokens=tokens,
                lemmas=lemmas,
            ),
            -(r.get('id') or 0),
        ),
    )

    # Prefer explicit DOC-/LGL- hits; otherwise keep top semantic matches with score > 0.
    scored = []
    for row in ranked:
        s = _score_document_row(
            row,
            doc_codes=doc_codes,
            approval_codes=approval_codes,
            tokens=tokens,
            lemmas=lemmas,
        )
        if doc_codes or approval_codes:
            if s >= 40:
                scored.append(row)
        elif s > 0:
            scored.append(row)
    if not scored and (doc_codes or approval_codes):
        # Explicit code asked but nothing matched in scope.
        return []
    if not scored:
        # Generic "summarize documents" with no matcher — take newest in scope (capped).
        scored = ranked[:limit]

    evidence_docs: list[dict[str, Any]] = []
    for row in scored[:limit]:
        extract = extract_document_text(
            row.get('file_path'),
            document_type=row.get('document_type'),
        )
        evidence_docs.append(document_excerpt_for_prompt(row, extract))
    return evidence_docs


def retrieve_evidence(conn, user: Mapping[str, Any], question: str) -> dict[str, Any]:
    """Build a scoped evidence pack for the question (no LLM call)."""
    user_id, role = user['id'], user['role']
    today = app_today()
    scope_sql, scope_params = _scope_clause(conn, user_id, role, alias='a')
    codes = extract_approval_codes(question)
    want_docs = detect_document_intent(question)
    want_open = detect_open_filter(question)
    status = detect_status_filter(question)
    tokens = _tokens(question)
    want_due = _question_wants_due(question)
    want_overdue = _question_wants_overdue(question)
    want_renewal = _question_wants_renewal(question)
    want_assignees = _question_wants_assignees(question)
    # "My attention / my approvals" → assignee filter for Legal Executives (managers stay org-wide).
    want_mine = _question_wants_mine(question) and role == EXECUTIVE
    project_terms = _project_query_terms(question, tokens)

    mine_sql = ''
    mine_params: list = []
    if want_mine:
        mine_sql = f' AND {approvals_for_user_sql("a")}'
        mine_params = [user_id, user_id]

    # Summary counts
    total = conn.execute(
        f"SELECT COUNT(*) FROM approvals a WHERE 1=1{scope_sql}{mine_sql}",
        (*scope_params, *mine_params),
    ).fetchone()[0]
    open_count = conn.execute(
        f"""SELECT COUNT(*) FROM approvals a
            WHERE a.current_status NOT IN ('Approved', 'Rejected', 'Expired')
            {scope_sql}{mine_sql}""",
        (*scope_params, *mine_params),
    ).fetchone()[0]

    # Candidate approvals: search hits + recent
    by_id: dict[int, dict] = {}

    def add_rows(rows):
        for row in rows:
            item = _public_approval(row, today)
            by_id[item['id']] = item

    # Explicit codes (still location-scoped; mine filter applied later if asked)
    for code in codes:
        rows = conn.execute(
            _base_select() + scope_sql + mine_sql + " AND UPPER(a.approval_code) = ?",
            (*scope_params, *mine_params, code.upper()),
        ).fetchall()
        add_rows(rows)

    # Status filter — load ONLY that status (do not mix with unrelated recent rows).
    status_sql = ''
    status_params: list = []
    if status:
        status_sql = ' AND a.current_status = ?'
        status_params = [status]
        rows = conn.execute(
            _base_select() + scope_sql + mine_sql + status_sql + " ORDER BY a.id DESC LIMIT ?",
            (*scope_params, *mine_params, *status_params, MAX_LIST),
        ).fetchall()
        add_rows(rows)
    elif want_open:
        # Pending / open / yet-to-be-approved → all non-closed statuses.
        placeholders = ','.join('?' * len(CLOSED_STATUSES))
        status_sql = f' AND a.current_status NOT IN ({placeholders})'
        status_params = list(CLOSED_STATUSES)
        rows = conn.execute(
            _base_select() + scope_sql + mine_sql + status_sql + " ORDER BY a.id DESC LIMIT ?",
            (*scope_params, *mine_params, *status_params, MAX_LIST),
        ).fetchall()
        add_rows(rows)

    # Renewal / due questions — pull actionable rows explicitly (not only "recent").
    if want_due and not status and not want_open:
        if want_overdue:
            # Every unfiled approval past its deadline, however old (not just the recent ones).
            placeholders = ','.join('?' * len(PRE_SUBMISSION_STATUSES))
            rows = conn.execute(
                _base_select() + scope_sql + mine_sql
                + f" AND a.current_status IN ({placeholders}) AND a.official_deadline IS NOT NULL"
                  " AND a.official_deadline < ? ORDER BY a.official_deadline ASC LIMIT ?",
                (*scope_params, *mine_params, *PRE_SUBMISSION_STATUSES, today.isoformat(), MAX_LIST),
            ).fetchall()
            add_rows(rows)
        if want_renewal:
            rows = conn.execute(
                _base_select() + scope_sql + mine_sql + """ AND (
                    a.current_status = 'Expired'
                    OR a.renewal_required = 1
                    OR a.renewal_due_date IS NOT NULL
                ) ORDER BY a.id DESC LIMIT ?""",
                (*scope_params, *mine_params, MAX_LIST),
            ).fetchall()
            add_rows(rows)
        rows = conn.execute(
            _base_select() + scope_sql + mine_sql + """ AND (
                a.official_deadline IS NOT NULL
                OR a.renewal_due_date IS NOT NULL
                OR a.validity_expiry_date IS NOT NULL
                OR a.current_status = 'Expired'
            ) ORDER BY a.id DESC LIMIT ?""",
            (*scope_params, *mine_params, MAX_LIST),
        ).fetchall()
        add_rows(rows)

    # Project-scoped load (exact-friendly: "project b" → name Project B, not Bhooja).
    if project_terms and not codes:
        for term in project_terms:
            t = term.strip()
            if not t:
                continue
            if len(t) == 1:
                # Exact trailing word / single-letter project name only.
                rows = conn.execute(
                    _base_select() + scope_sql + mine_sql + status_sql + """ AND (
                        LOWER(TRIM(p.name)) = ?
                        OR LOWER(TRIM(p.name)) = ?
                        OR LOWER(p.name) LIKE ?
                        OR LOWER(p.code) = ?
                    ) ORDER BY a.id DESC LIMIT ?""",
                    (
                        *scope_params, *mine_params, *status_params,
                        t.lower(),
                        f'project {t.lower()}',
                        f'% {t.lower()}',
                        t.lower(),
                        MAX_LIST,
                    ),
                ).fetchall()
                add_rows(rows)
            else:
                like = f"%{t}%"
                rows = conn.execute(
                    _base_select() + scope_sql + mine_sql + status_sql + """ AND (
                        p.name LIKE ? OR p.code LIKE ?
                    ) ORDER BY a.id DESC LIMIT ?""",
                    (*scope_params, *mine_params, *status_params, like, like, MAX_LIST),
                ).fetchall()
                add_rows(rows)

    # Token / free-text search (scoped to status when the user asked for one)
    search_terms = [t for t in tokens[:5] if t.lower() not in {
        'expired', 'approved', 'rejected', 'submitted', 'draft', 'clarification', 'clarifications',
        'renewal', 'renewals', 'deadline', 'overdue', 'upcoming', 'attention', 'urgent',
        'who', 'legal', 'executive', 'executives', 'taking', 'care', 'assignee', 'assigned',
        'my', 'mine', 'me', 'need', 'needs',
    }]
    if not status and not want_open and not want_due and not project_terms and (search_terms or not codes):
        # Broad recent set only for open-ended questions without an explicit list intent.
        recent = conn.execute(
            _base_select() + scope_sql + mine_sql + " ORDER BY a.updated_at DESC, a.id DESC LIMIT ?",
            (*scope_params, *mine_params, MAX_LIST),
        ).fetchall()
        add_rows(recent)

    if search_terms and not project_terms:
        for term in search_terms:
            like = f"%{term}%"
            rows = conn.execute(
                _base_select() + scope_sql + mine_sql + status_sql + """ AND (
                    a.approval_code LIKE ? OR a.approval_type LIKE ? OR a.authority_name LIKE ?
                    OR a.reference_number LIKE ? OR p.name LIKE ? OR p.code LIKE ?
                    OR a.remarks LIKE ? OR a.assigned_to_name LIKE ?
                ) ORDER BY a.id DESC LIMIT ?""",
                (*scope_params, *mine_params, *status_params, like, like, like, like, like, like, like, like, 30),
            ).fetchall()
            add_rows(rows)

    # Status / open / due / mine / assignee / project lists keep the full filtered set.
    list_mode = bool(status or want_open or want_due or want_mine or want_assignees or project_terms)
    evidence_cap = MAX_STATUS_LIST if list_mode else MAX_EVIDENCE_APPROVALS
    ranked = sorted(
        by_id.values(),
        key=lambda item: (
            -score_approval(item, tokens, codes, want_due=want_due, project_terms=project_terms),
            -(item.get('id') or 0),
        ),
    )[:evidence_cap]

    # Hard filters so cards/evidence never contradict the question.
    if status:
        ranked = [a for a in ranked if (a.get('current_status') or '') == status]
    elif want_open:
        ranked = [a for a in ranked if (a.get('current_status') or '') not in CLOSED_STATUSES]
    # Only apply project hard-filter when the user named a project (not when terms are empty
    # noise). Keep explicitly requested approval codes even if project filter is active.
    if project_terms:
        kept_codes = {c.upper() for c in codes}
        project_hits = _filter_by_project(ranked, project_terms)
        if kept_codes:
            code_hits = [
                a for a in ranked
                if (a.get('approval_code') or '').upper() in kept_codes
            ]
            by_keep = {a['id']: a for a in project_hits}
            for a in code_hits:
                by_keep[a['id']] = a
            ranked = list(by_keep.values())
        else:
            ranked = project_hits
    if want_due and not status:
        if want_overdue:
            due_only = [a for a in ranked if _is_submission_overdue(a, today)]
        elif want_renewal:
            due_only = [a for a in ranked if _needs_renewal(a, today)]
        else:
            due_only = [a for a in ranked if _is_due_item(a, today)]
        ranked = due_only

    # Attach full assignee lists (permissions source of truth).
    ensure_assignee_schema(conn)
    for item in ranked:
        attach_assignees(conn, item)

    # "My attention / my approvals" — keep only rows where this executive is an assignee.
    if want_mine:
        ranked = [a for a in ranked if _user_is_on_approval(a, user_id)]

    # Projects in scope
    ensure_location_schema(conn)
    loc_sql, loc_params = projects_location_clause(conn, user_id, role, alias='p')
    project_rows = conn.execute(
        f"""SELECT p.id, p.code, p.name, p.location, p.location_id, p.status, p.rera_number,
                   p.project_manager, p.start_date, p.estimated_completion
            FROM projects p WHERE 1=1{loc_sql}
            ORDER BY p.name COLLATE NOCASE LIMIT 80""",
        loc_params,
    ).fetchall()
    projects = [dict(r) for r in project_rows]
    if project_terms:
        projects = _filter_by_project(projects, project_terms, name_key='name', code_key='code')
        projects = projects[:MAX_EVIDENCE_PROJECTS]
    elif tokens:
        def pscore(p):
            name, code = p.get('name') or '', p.get('code') or ''
            blob = f"{name} {code} {p.get('location')} {p.get('rera_number')}".lower()
            return sum(5 for t in tokens if len(t) >= 3 and t.lower() in blob)
        projects = sorted(projects, key=lambda p: (-pscore(p), p.get('name') or ''))[:MAX_EVIDENCE_PROJECTS]
    else:
        projects = projects[:MAX_EVIDENCE_PROJECTS]

    # Active renewals for ranked approvals
    renewal_notes = []
    if ranked:
        ids = [a['id'] for a in ranked]
        placeholders = ','.join('?' * len(ids))
        for r in conn.execute(
            f"""SELECT renewal_code, approval_id, status, cycle_number, submission_date,
                       new_validity_expiry_date, new_renewal_due_date
                FROM renewals
                WHERE approval_id IN ({placeholders})
                  AND status IN ('Initiated', 'Submitted', 'Under Review', 'Clarification Required')
                ORDER BY id DESC""",
            ids,
        ):
            renewal_notes.append(dict(r))

    documents: list[dict[str, Any]] = []
    if want_docs:
        documents = retrieve_document_evidence(conn, user, question)

    scope_label = 'organisation' if role != EXECUTIVE else 'location'
    card_limit = MAX_STATUS_LIST if list_mode else MAX_CARDS_DEFAULT
    return {
        'as_of_date': today.isoformat(),
        'scope': scope_label,
        'user': {'name': user.get('name'), 'role': role},
        'summary': {
            'total_approvals_visible': total,
            'open_approvals_visible': open_count,
            'approvals_in_evidence': len(ranked),
            'projects_in_evidence': len(projects),
            'documents_in_evidence': len(documents),
        },
        'approvals': ranked,
        'projects': projects,
        'documents': documents,
        'active_renewals': renewal_notes,
        'query_hints': {
            'approval_codes': codes,
            'document_codes': extract_document_codes(question),
            'status_filter': status,
            'want_open': want_open,
            'want_documents': want_docs,
            'tokens': tokens,
            'want_due': want_due,
            'want_overdue': want_overdue,
            'want_renewal': want_renewal,
            'want_assignees': want_assignees,
            'want_mine': want_mine,
            'project_terms': project_terms,
        },
        'cards': [] if want_docs else [approval_card(a) for a in ranked[:card_limit]],
    }


def build_messages(question: str, evidence: Mapping[str, Any]) -> list[dict[str, str]]:
    # Compact evidence for the model (structured JSON is easier for Gemma to cite).
    hints = evidence.get('query_hints') or {}
    want_docs = bool(hints.get('want_documents'))
    from datetime import date as date_cls
    try:
        today = date_cls.fromisoformat(str(evidence.get('as_of_date'))[:10])
    except (TypeError, ValueError):
        today = None
    compact = {
        'as_of_date': evidence.get('as_of_date'),
        'scope': evidence.get('scope'),
        'user': evidence.get('user'),
        'summary': evidence.get('summary'),
        'status_filter': hints.get('status_filter'),
        'documents': evidence.get('documents') or [],
        'approvals': [
            {
                'code': a.get('approval_code'),
                'type': a.get('approval_type'),
                'status': a.get('current_status'),
                'priority': a.get('priority'),
                'authority': a.get('authority_short_name') or a.get('authority_name'),
                'project': a.get('project_name'),
                'project_code': a.get('project_code'),
                'location': a.get('location_name'),
                'assignee': a.get('assigned_to_name'),
                'assignees': [
                    p.get('name') for p in (a.get('assignees') or [])
                    if isinstance(p, Mapping) and p.get('name')
                ] or ([a.get('assigned_to_name')] if a.get('assigned_to_name') else []),
                'deadline': a.get('official_deadline'),
                'submission_delay_days': submission_delay_days(a, today) if today else None,
                'validity': a.get('validity_expiry_date'),
                'renewal_due': a.get('renewal_due_date'),
                'reference': a.get('reference_number'),
                'preparation_should_begin': a.get('preparation_should_begin'),
            }
            for a in (evidence.get('approvals') or [])[: (5 if want_docs else None)]
        ],
        'projects': [
            {
                'code': p.get('code'),
                'name': p.get('name'),
                'location': p.get('location'),
                'status': p.get('status'),
                'rera': p.get('rera_number'),
                'manager': p.get('project_manager'),
            }
            for p in (evidence.get('projects') or [])[: (5 if want_docs else None)]
        ],
        'active_renewals': [] if want_docs else (evidence.get('active_renewals') or []),
    }
    focus = (
        "\nFocus: summarize the document excerpt(s) in evidence.documents. "
        "Do not invent text that is not in an excerpt.\n"
        if want_docs else ""
    )
    user_content = (
        f"QUESTION:\n{question.strip()}\n"
        f"{focus}\n"
        f"EVIDENCE (JSON — answer only from this):\n{json.dumps(compact, ensure_ascii=False)}"
    )
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': user_content},
    ]


def _invoke_chat(
    messages: Sequence[Mapping[str, Any]],
    *,
    max_tokens: int,
    chat_fn: Optional[Callable[[Sequence[Mapping[str, Any]]], str]] = None,
    on_token: Optional[Callable[[str], None]] = None,
) -> str:
    """Call the model (streaming into on_token when possible) and return full assistant text."""
    if chat_fn is not None:
        return chat_fn(messages)
    provider = get_chat_provider()
    cap = min(provider.config.max_tokens, max_tokens)
    if on_token is not None:
        parts: list[str] = []
        try:
            for delta in provider.chat_stream(messages, max_tokens=cap):
                if not delta:
                    continue
                parts.append(delta)
                on_token(delta)
        except AIProviderConnectionError as exc:
            raise RuntimeError(
                f'The AI model server is unreachable. Check VLLM_BASE_URL. ({exc})'
            ) from exc
        except AIProviderTimeoutError as exc:
            raise RuntimeError(
                f'The AI model timed out. Try again or increase VLLM_HTTP_TIMEOUT_S. ({exc})'
            ) from exc
        except AIProviderAPIError as exc:
            raise RuntimeError(f'The AI model returned an error: {exc}') from exc
        except AIProviderError as exc:
            raise RuntimeError(f'AI provider error: {exc}') from exc
        return ''.join(parts)
    try:
        return provider.chat(messages, max_tokens=cap)
    except AIProviderConnectionError as exc:
        raise RuntimeError(
            f'The AI model server is unreachable. Check VLLM_BASE_URL. ({exc})'
        ) from exc
    except AIProviderTimeoutError as exc:
        raise RuntimeError(
            f'The AI model timed out. Try again or increase VLLM_HTTP_TIMEOUT_S. ({exc})'
        ) from exc
    except AIProviderAPIError as exc:
        raise RuntimeError(f'The AI model returned an error: {exc}') from exc
    except AIProviderError as exc:
        raise RuntimeError(f'AI provider error: {exc}') from exc


# ---------------------------------------------------------------------------------------------
# One approval: "status of irrigation approval in project B", "who is handling the Fire NOC
# for Avatar", "documents for LGL-2026-004". Answered from live rows, never by the model.
# ---------------------------------------------------------------------------------------------
_FOCUS_STOP = frozenset({
    'what', 'whats', 'is', 'the', 'of', 'in', 'on', 'for', 'at', 'to', 'a', 'an', 'and', 'or',
    'status', 'stage', 'state', 'current', 'currently', 'now', 'latest', 'update', 'updates',
    'progress', 'where', 'it', 'its', 'this', 'that', 'there', 'tell', 'me', 'show', 'give',
    'please', 'can', 'you', 'could', 'would', 'i', 'my', 'our', 'about', 'with', 'how', 'doing',
    'going', 'happening', 'has', 'have', 'had', 'been', 'was', 'are', 'does', 'do', 'did',
    'approval', 'approvals', 'project', 'projects', 'application', 'applications', 'case',
    'who', 'whom', 'whose', 'dealing', 'deals', 'deal', 'handling', 'handles', 'handle',
    'handled', 'working', 'works', 'assigned', 'assignee', 'assignees', 'responsible',
    'charge', 'owner', 'owns', 'looking', 'after', 'taking', 'care', 'person', 'executive',
    'legal', 'by', 'which', 'all', 'any', 'get', 'find', 'open', 'see', 'view', 'list',
    'executives', 'people', 'team', 'someone', 'anyone', 'they', 'them', 'those', 'these',
    'document', 'documents', 'doc', 'docs', 'file', 'files', 'pdf', 'pdfs', 'attachment',
    'attachments', 'paperwork', 'uploaded', 'upload', 'uploads', 'papers', 'paper',
})
# Words that describe almost every approval; used only when nothing more specific was said.
_FOCUS_GENERIC = frozenset({'noc', 'clearance', 'certificate', 'permission', 'permit', 'sanction',
                            'consent', 'registration', 'renewal'})
_FOCUS_WHO_RE = re.compile(
    r'\b(who|whom|whose|dealing|handling|handles|handled|working\s+on|assigned|assignee|'
    r'responsible|in\s+charge|looking\s+after|taking\s+care)\b', re.I)
_FOCUS_DOC_RE = re.compile(
    r'\b(document|documents|doc|docs|file|files|pdf|attachments?|paperwork|uploaded|papers?)\b', re.I)
_FOCUS_STATUS_RE = re.compile(
    r'\b(status|stage|state|where\s+is|progress|update|happening|current|how\s+is|what\s+about)\b', re.I)
_HOW_TO_RE = re.compile(r'\b(how\s+(do|can|should)\s+i|how\s+to|where\s+do\s+i|can\s+i|steps?\s+to)\b', re.I)
MAX_FOCUS_MATCHES = 6


def _focus_terms(question: str, project_terms: Sequence[str]) -> tuple[list[str], list[str]]:
    """(specific, generic) words naming the approval itself (type / authority), minus filler and
    the project name."""
    project_words = {w.lower() for t in project_terms for w in re.split(r'\s+', t or '') if w}
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9&-]*", question or '')
    specific, generic = [], []
    for w in words:
        low = w.lower()
        if low in _FOCUS_STOP or low in project_words or len(low) < 3:
            continue
        if APPROVAL_CODE_RE.fullmatch(w) or DOCUMENT_CODE_RE.fullmatch(w):
            continue
        bucket = generic if low in _FOCUS_GENERIC else specific
        if low not in bucket:
            bucket.append(low)
    return specific, generic


def _approval_matches_terms(item: Mapping[str, Any], terms: Sequence[str]) -> bool:
    blob = ' '.join(str(item.get(k) or '') for k in (
        'approval_type', 'authority_name', 'authority_short_name', 'authority_code',
        'approval_code', 'reference_number')).lower()
    return all(t in blob for t in terms)


def _fmt_day(raw) -> Optional[str]:
    from datetime import date as date_cls
    try:
        return date_cls.fromisoformat(str(raw)[:10]).strftime('%d %b %Y')
    except (TypeError, ValueError):
        return None


def _focus_documents(conn, approval_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT document_code, title, category, verification_status, upload_date
           FROM documents WHERE approval_id = ? ORDER BY id DESC LIMIT 10""",
        (approval_id,)).fetchall()
    return [dict(r) for r in rows]


def _focus_open_renewal(conn, approval_id: int) -> Optional[dict[str, Any]]:
    row = conn.execute(
        """SELECT renewal_code, status FROM renewals WHERE approval_id = ?
             AND status IN ('Initiated', 'Submitted', 'Under Review', 'Clarification Required')
           ORDER BY id DESC LIMIT 1""", (approval_id,)).fetchone()
    return dict(row) if row else None


_FOCUS_DOCS_SHOWN = 5


def _focus_status(conn, item: Mapping[str, Any]) -> str:
    """'**Under Review** (submitted 02 Nov 2026)' — the status plus the one date that matters."""
    status = item.get('current_status') or 'Unknown'
    renewal = _focus_open_renewal(conn, item['id']) if status in ('Approved', 'Expired') else None
    renewal_note = (f"; renewal {renewal.get('renewal_code') or ''} is **{renewal['status']}**"
                    .replace('  ', ' ') if renewal else '')
    if status == 'Approved':
        day = _fmt_day(item.get('validity_expiry_date'))
        return f"**Approved**" + (f", valid until {day}" if day else '') + renewal_note
    if status == 'Expired':
        day = _fmt_day(item.get('validity_expiry_date'))
        text = "**Expired**" + (f" on {day}" if day else '') + " (it was approved earlier)"
        return text + (renewal_note or '; no renewal started yet')
    if status in ('Draft', 'Documents Pending', 'Ready for Submission'):
        day = _fmt_day(item.get('official_deadline'))
        return f"**{status}**" + (f", submission deadline {day}" if day else '')
    if status in ('Submitted', 'Under Review', 'Clarification Required'):
        day = _fmt_day(item.get('submission_date'))
        return f"**{status}**" + (f" (submitted {day})" if day else '')
    return f"**{status}**"


def _focus_block(conn, item: Mapping[str, Any], today, *, want_who: bool, want_docs: bool,
                 want_status: bool) -> str:
    """One approval as a heading plus only the pointers that were asked for. A late submission
    always brings its delay and the people assigned; document questions always state both."""
    delay = _delay_text(item, today)
    lines = [f"### {_approval_label(item)}",
             f"- **Project:** {item.get('project_name') or NOT_AVAILABLE}"]
    if want_status or not (want_who or want_docs):
        lines.append(f"- **Status:** {_focus_status(conn, item)}")
    if want_docs:
        docs = _focus_documents(conn, item['id'])
        if not docs:
            lines.append("- **Documents:** none uploaded yet")
        elif len(docs) == 1:
            d = docs[0]
            lines.append(f"- **Document:** {d.get('document_code')} — {d.get('title') or 'Untitled'}"
                         f" ({d.get('verification_status') or NOT_AVAILABLE})")
        else:
            lines.append(f"- **Documents ({len(docs)}):**")
            lines.append(_markdown_table(docs, (
                ('Document', lambda d: d.get('document_code')),
                ('Title', lambda d: d.get('title') or 'Untitled'),
                ('Verification', lambda d: d.get('verification_status')),
            ), limit=_FOCUS_DOCS_SHOWN))
    if delay or want_docs:
        lines.append(f"- **Delay:** {delay or 'None'}")
    if want_who or want_docs or delay:
        lines.append(f"- **Assigned to:** {_assigned_text(item)}")
    return '\n'.join(lines)


def _named_projects(question: str, items: Sequence[Mapping[str, Any]],
                    approval_words: set) -> set:
    """Project ids the question names ('my home avatar', 'project b'). Words shared by every
    project ('my', 'home') or that also name approval types never decide on their own; the
    project(s) matching the most distinctive words win."""
    q_words = set(re.findall(r'[a-z0-9]+', (question or '').lower()))
    letter = re.search(r'\bprojects?\s+([a-z0-9])(?![a-z0-9])', question or '', re.I)
    letter = letter.group(1).lower() if letter else None
    names = {}
    for a in items:
        pid = a.get('project_id')
        if pid is not None and pid not in names:
            names[pid] = {w for w in re.split(r'[^a-z0-9]+', (a.get('project_name') or '').lower())
                          if w and w not in ('project', 'projects')}
    if not names:
        return set()
    freq = {}
    for words in names.values():
        for w in words:
            freq[w] = freq.get(w, 0) + 1
    scores = {}
    for pid, words in names.items():
        hits = [w for w in words & q_words
                if (len(w) >= 3 or w == letter) and w not in approval_words]
        if not any(freq[w] < len(names) for w in hits) and not (len(names) == 1 and hits):
            continue
        scores[pid] = (len(hits), sum(1 / freq[w] for w in hits))
    if not scores:
        return set()
    best = max(scores.values())
    return {pid for pid, s in scores.items() if s == best}


def _focused_approval_answer(conn, user: Mapping[str, Any], question: str) -> Optional[dict[str, Any]]:
    """Answer questions about one specific approval, or None to fall through to list answers."""
    q = question or ''
    codes = extract_approval_codes(q)
    project_terms = _project_query_terms(q, _tokens(q))
    want_who = bool(_FOCUS_WHO_RE.search(q))
    # Summarise / explain a document's contents stays with the document reader.
    want_docs = bool(_FOCUS_DOC_RE.search(q)) and not _DOC_SUMMARIZE_RE.search(q)
    want_status = bool(_FOCUS_STATUS_RE.search(q))
    if not (want_who or want_docs or want_status or codes):
        return None
    if _HOW_TO_RE.search(q) and not codes:
        return None
    # Narratives ("explain the history of …", "why is it stuck") are for the model.
    if re.search(r'\b(explain|history|narrative|timeline|why|summar\w*|describe)\b', q, re.I):
        return None
    # List-style asks ("expired approvals", "my open approvals") keep their own answers.
    if (detect_status_filter(q) or detect_open_filter(q) or _question_wants_due(q)
            or _question_wants_mine(q)) and not codes:
        return None

    specific, generic = _focus_terms(q, project_terms)
    terms = specific or generic
    if not codes and not terms:
        return None

    user_id, role = user['id'], user['role']
    today = app_today()
    scope_sql, scope_params = _scope_clause(conn, user_id, role, alias='a')
    rows = conn.execute(_base_select() + scope_sql + " ORDER BY a.id DESC LIMIT 500",
                        scope_params).fetchall()
    all_items = [_public_approval(r, today) for r in rows]
    # Words that name some approval type / authority ("executives" or a project name do not).
    known = ' '.join(
        ' '.join(str(a.get(k) or '') for k in ('approval_type', 'authority_name',
                                                'authority_short_name', 'authority_code'))
        for a in all_items).lower()
    known += ' ' + ' '.join(
        f"{r['name'] or ''} {r['short_name'] or ''} {r['code'] or ''}"
        for r in conn.execute("SELECT name, short_name, code FROM authorities").fetchall()).lower()
    known_words = set(re.findall(r'[a-z0-9]+', known))

    items = all_items
    if not codes:
        named = _named_projects(q, all_items, known_words)
        if named:
            items = [a for a in all_items if a.get('project_id') in named]
            project_terms = project_terms or ['named']
            name_words = {w for a in items
                          for w in re.split(r'[^a-z0-9]+', (a.get('project_name') or '').lower())}
            specific = [t for t in specific if t not in name_words]
            generic = [t for t in generic if t not in name_words]
        elif project_terms:
            items = _filter_by_project(all_items, project_terms)
        specific = [t for t in specific if t in known]
        generic = [t for t in generic if t in known]
        terms = specific or generic
        if not terms:
            return None
    if codes:
        wanted = {c.upper() for c in codes}
        matches = [a for a in items if (a.get('approval_code') or '').upper() in wanted]
    else:
        matches = [a for a in items if _approval_matches_terms(a, terms)]
        if not matches and specific and generic:
            matches = [a for a in items if _approval_matches_terms(a, specific)]

    project_label = None
    if project_terms:
        names = {(a.get('project_name') or '') for a in items}
        project_label = next(iter(names)) if len(names) == 1 else None

    scope = 'organisation' if role != EXECUTIVE else 'location'
    base = {'scope': scope, 'read_only': True,
            'evidence_summary': {'approvals_in_evidence': len(matches), 'projects_in_evidence': 0}}

    if not matches:
        if not project_terms and not codes:
            return None   # nothing specific enough — let the general path try
        asked = ', '.join(codes) or ' '.join(terms)
        where = f" under **{project_label}**" if project_label else ''
        if project_terms and items:
            kinds = sorted({a.get('approval_type') or '' for a in items if a.get('approval_type')})
            answer = (f"I couldn't find a **{asked}** approval{where}. "
                      f"It has: " + ', '.join(f"**{k}**" for k in kinds[:8]) + '.')
        else:
            answer = f"I couldn't find **{asked}**{where} in your visible records."
        return {**base, 'answer': answer, 'headline': answer, 'cards': [], 'cited_approval_codes': []}

    if len(matches) > MAX_FOCUS_MATCHES and not codes:
        return None   # too broad ("status of NOC") — the list answer is more useful

    ensure_assignee_schema(conn)
    for item in matches:
        attach_assignees(conn, item)
    if len(matches) == 1 or want_docs:
        answer = '\n\n'.join(_focus_block(conn, a, today, want_who=want_who, want_docs=want_docs,
                                          want_status=want_status) for a in matches)
    else:
        columns = [('Approval', _approval_label), ('Project', lambda a: a.get('project_name'))]
        if want_status or not want_who:
            columns.append(('Status', lambda a: a.get('current_status')))
            columns.append(('Key date / delay', lambda a: _date_text(a, today)))
        columns.append(('Assigned to', _assigned_text))
        answer = f"### {len(matches)} matching approvals\n" + _markdown_table(matches, columns)
    return {**base, 'answer': answer, 'headline': answer, 'cards': [],
            'cited_approval_codes': [a.get('approval_code') for a in matches if a.get('approval_code')]}


def answer_question(
    conn,
    user: Mapping[str, Any],
    question: str,
    *,
    chat_fn: Optional[Callable[[Sequence[Mapping[str, Any]]], str]] = None,
    history: Optional[Sequence[Mapping[str, Any]]] = None,
    on_token: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Retrieve scoped evidence and (unless chat_fn provided) call the configured vLLM provider.

    When ``on_token`` is set and the model path runs, text deltas are pushed as they arrive
    (lower perceived latency). Deterministic / help answers ignore ``on_token``.
    """
    raw = (question or '').strip()
    if not raw:
        raise ValueError('Question is required.')
    if len(raw) > MAX_QUESTION_LEN:
        raise ValueError(f'Question is too long (max {MAX_QUESTION_LEN} characters).')

    # Slang / casual phrasing → clearer intent text, then follow-up resolution.
    q = resolve_follow_up(normalize_casual_question(raw), history)
    q = normalize_casual_question(q)

    # Unrelated / empty chatter → ask for a CSCD-centric prompt (no vague "I am not sure").
    if _looks_off_topic(q) and not help_should_handle(q):
        return _off_topic_payload(user)

    want_workload = _question_wants_workload(q)
    want_roster = _question_wants_executive_roster(q)
    # People / workload questions: executives (and counts), never approval-card dumps.
    if want_workload or want_roster:
        answer = (
            _list_executive_workload(conn, user) if want_workload
            else _list_legal_executives(conn, user)
        )
        return {
            'answer': answer,
            'headline': answer,
            'cards': [],
            'scope': 'organisation' if user.get('role') != EXECUTIVE else 'location',
            'evidence_summary': {'approvals_in_evidence': 0, 'projects_in_evidence': 0},
            'cited_approval_codes': [],
            'read_only': True,
        }

    # One specific approval: status / who handles it / its documents, from live rows.
    focused = _focused_approval_answer(conn, user, q)
    if focused is not None:
        return focused

    # How-to / product help grounded in the real UI + workflow (no invented features).
    if help_should_handle(q):
        help_answer = format_help_answer(user, q)
        if help_answer:
            return {
                'answer': help_answer,
                'headline': help_answer,
                'cards': [],
                'scope': 'organisation' if user.get('role') != EXECUTIVE else 'location',
                'evidence_summary': {
                    'approvals_in_evidence': 0,
                    'projects_in_evidence': 0,
                    'help': True,
                },
                'cited_approval_codes': [],
                'read_only': True,
            }

    evidence = retrieve_evidence(conn, user, q)
    cards = evidence.get('cards') or []
    approvals = evidence.get('approvals') or []
    documents = evidence.get('documents') or []
    hints = evidence.get('query_hints') or {}
    status = hints.get('status_filter')
    want_open = bool(hints.get('want_open'))
    want_docs = bool(hints.get('want_documents'))
    want_due = bool(hints.get('want_due'))
    want_overdue = bool(hints.get('want_overdue'))
    want_renewal = bool(hints.get('want_renewal'))
    want_assignees = bool(hints.get('want_assignees'))
    want_mine = bool(hints.get('want_mine'))
    project_terms = hints.get('project_terms') or []
    want_detail = _question_wants_detail(q) or _FOLLOW_UP_RE.match(raw) is not None

    # Project label from the filtered approvals/cards (never from a loosely matched project list).
    project_names = []
    seen_proj = set()
    for item in approvals:
        name = (item.get('project_name') or '').strip()
        if name and name.lower() not in seen_proj:
            seen_proj.add(name.lower())
            project_names.append(name)
    project_label = project_names[0] if len(project_names) == 1 else None

    # Document summarization — grounded on extracted excerpts (or a clear miss).
    if want_docs:
        if not documents:
            answer = (
                "I could not find a matching document in your visible records. "
                "Try the document code (e.g. **DOC-2026-001**), title keywords, "
                "or the linked approval code."
            )
            return {
                'answer': answer,
                'headline': answer,
                'cards': [],
                'scope': evidence.get('scope'),
                'evidence_summary': evidence.get('summary'),
                'cited_approval_codes': [],
                'cited_document_codes': [],
                'read_only': True,
            }
        readable = [d for d in documents if d.get('text_available') and d.get('excerpt')]
        if not readable:
            lines = [
                f"**{len(documents)}** document(s) matched, but no extractable text was available:"
            ]
            for d in documents:
                code = d.get('document_code') or 'document'
                title = d.get('title') or 'Untitled'
                reason = d.get('extract_reason') or 'No text layer.'
                lines.append(f"- **{code}** — {title}: {reason}")
            answer = '\n'.join(lines)
            return {
                'answer': answer,
                'headline': answer,
                'cards': [],
                'scope': evidence.get('scope'),
                'evidence_summary': evidence.get('summary'),
                'cited_approval_codes': [
                    d.get('approval_code') for d in documents if d.get('approval_code')
                ],
                'cited_document_codes': [
                    d.get('document_code') for d in documents if d.get('document_code')
                ],
                'read_only': True,
            }

        messages = build_messages(q, evidence)
        answer = _invoke_chat(
            messages,
            max_tokens=CHAT_DOC_MAX_TOKENS,
            chat_fn=chat_fn,
            on_token=on_token,
        )

        # Light fallback if the model returns empty.
        if not (answer or '').strip():
            d0 = readable[0]
            answer = (
                f"**{(d0.get('document_code') or 'Document')}** — {d0.get('title') or 'Untitled'}:\n"
                f"{(d0.get('excerpt') or '')[:600]}"
            )
        return {
            'answer': (answer or '').strip(),
            'headline': (answer or '').strip(),
            'cards': [],
            'scope': evidence.get('scope'),
            'evidence_summary': evidence.get('summary'),
            'cited_approval_codes': [
                d.get('approval_code') for d in documents if d.get('approval_code')
            ],
            'cited_document_codes': [
                d.get('document_code') for d in documents if d.get('document_code')
            ],
            'read_only': True,
        }

    # Fact questions answered from live filtered rows only (no model improvisation).
    named_codes = extract_approval_codes(q)
    # Fact questions from live rows. Explicit approval-code lookups still use the model
    # (unless also a status/open/assignee/due list question).
    deterministic = bool(
        status or want_open or want_due or want_mine or want_assignees
        or (project_terms and not named_codes)
    )
    today = app_today()
    yours = ' assigned to you' if want_mine else ''
    if status:
        answer = _records_answer(
            f"{status} approvals{yours}", approvals, today, project_label=project_label, show_status=False,
            empty=f"No **{status}** approvals{yours} in your visible records.")
    elif want_open:
        answer = _records_answer(
            f"Open approvals{yours}", approvals, today, project_label=project_label,
            empty=f"No open approvals{yours} in your visible records.")
    elif want_assignees:
        answer = _deterministic_assignee_answer(approvals, project_label=project_label)
    elif want_due:
        if want_overdue:
            title, header, empty = 'Overdue approvals', 'Delay', 'No overdue approvals'
        elif want_renewal:
            title, header, empty = 'Renewals due', 'Renewal / expiry', 'No renewals due'
        else:
            title, header, empty = 'Upcoming deadlines', 'Deadline / delay', 'No upcoming deadlines'
        answer = _records_answer(
            f"{title}{yours}", approvals, today, project_label=project_label, renewal=want_renewal,
            date_header=header, empty=f"{empty}{yours} in your visible records.")
    elif want_mine:
        answer = _records_answer(
            'Approvals assigned to you', approvals, today,
            empty='No approvals are assigned to you.')
    elif project_terms and not named_codes:
        answer = _records_answer(
            'Approvals', approvals, today, project_label=project_label,
            empty='No matching project was found in your visible records.')
    else:
        # No strong live filter — product help only for explicit how-to asks.
        help_fallback = None
        if not named_codes and not approvals and help_should_handle(q):
            help_fallback = format_help_answer(user, q)
        if help_fallback:
            answer = help_fallback
            cards = []
        else:
            messages = build_messages(q, evidence)
            answer = _invoke_chat(
                messages,
                max_tokens=CHAT_MAX_TOKENS,
                chat_fn=chat_fn,
                on_token=on_token,
            )

    # Live-data answers already list the records (codes in them open the record), so no cards.
    if deterministic:
        return {
            'answer': answer,
            'headline': answer,
            'cards': [],
            'scope': evidence['scope'],
            'evidence_summary': evidence['summary'],
            'cited_approval_codes': extract_approval_codes(answer),
            'read_only': True,
        }

    # Light by default: short text first. Actionable cards when the user asked for detail,
    # named a code, or the model cited codes (so those codes can be opened).
    cited_in_answer = extract_approval_codes(answer or '')
    heavy_dump = '\n|' not in (answer or '') and (
        (answer or '').count('\n-') >= 2
        or (answer or '').count('LGL-') >= 3
    )
    if want_assignees:
        cards = []
    elif named_codes or want_detail or cited_in_answer:
        # Keep / rebuild cards so the UI can open records (never leave a prose-only dump).
        if not cards and approvals:
            cards = [approval_card(a) for a in approvals[:MAX_STATUS_LIST]]
        if cited_in_answer:
            cited_set = {c.upper() for c in cited_in_answer}
            matched = [
                approval_card(a) for a in approvals
                if (a.get('approval_code') or '').upper() in cited_set
            ]
            if matched:
                cards = matched
        # Replace heavy model bullet dumps with a short line + openable cards.
        # Keep single-code answers (e.g. "status of LGL-…") as written.
        if cards and heavy_dump and not (named_codes and len(named_codes) == 1 and not want_detail):
            answer = _short_card_summary(
                f"approval(s) under **{project_label}**" if project_label else 'approval(s)',
                len(cards),
                with_detail_hint=False,
            )
    elif deterministic and not want_detail:
        cards = []
    else:
        # Open-ended summary with no detail request — text only.
        cards = []

    # Brief for the UI bubble; cards sit in a collapsible panel (not duplicated in prose).
    if cards and heavy_dump and (want_detail or len(cited_in_answer) >= 3):
        headline = _short_card_summary(
            f"approval(s) under **{project_label}**" if project_label else 'approval(s)',
            len(cards),
            with_detail_hint=False,
        )
        answer = headline
    elif deterministic:
        headline = answer
    elif project_label and cards:
        headline = _short_card_summary(
            f"approval(s) under **{project_label}**",
            len(cards),
            with_detail_hint=False,
        )
    elif cards:
        headline = _short_card_summary('approval(s)', len(cards), with_detail_hint=False)
    else:
        headline = (answer or '').strip() or "I could not find matching approvals in your visible records."

    if deterministic and not cards:
        answer = headline

    # Replace vague model fallbacks with a clear ask-for-a-better-prompt message.
    vague = re.fullmatch(
        r"(i('?m| am) not sure\.?|not sure\.?|i don'?t know\.?|no idea\.?)",
        (answer or '').strip(),
        re.I,
    )
    if vague and not cards and not deterministic:
        answer = OFF_TOPIC_REPLY
        headline = OFF_TOPIC_REPLY

    return {
        'answer': (answer or '').strip(),
        'headline': headline,
        'cards': cards,
        'scope': evidence['scope'],
        'evidence_summary': evidence['summary'],
        'cited_approval_codes': [c.get('code') for c in cards if c.get('code')],
        'read_only': True,
    }
