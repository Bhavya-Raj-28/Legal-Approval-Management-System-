/**
 * Legal Approval Management System - Main Enterprise Application
 * Inspired by ServiceNow Legal Service Delivery & Meon RERA Compliance Software
 * Built for the Legal Department of My Home Group
 */

const { useState, useEffect, useMemo, useRef } = React;

// ============================================================================
// 0. AUTHENTICATION PLUMBING
// The session itself lives on the server (HttpOnly cookie). The only thing JavaScript holds
// is the per-session CSRF token, which is sent on every state-changing request. Wrapping
// fetch once keeps every existing call site unchanged.
// ============================================================================
let csrfToken = null;
// The application's current date (YYYY-MM-DD), supplied by the server at sign-in so that overdue
// markers, default dates and the footer agree with the server's own date logic.
let appToday = new Date().toLocaleDateString('en-CA');
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
// Display dates as DD/MM/YYYY throughout the SPA. Storage/API and <input type="date"> stay YYYY-MM-DD.
const formatDay = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '').trim());
  return m ? `${m[3]}/${m[2]}/${m[1]}` : (iso || '');
};
// 'YYYY-MM-DD HH:MM:SS' -> '27/11/2026, 09:32'
const formatStamp = (ts) => {
  const m = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/.exec(String(ts || '').trim());
  return m ? `${formatDay(m[1])}, ${m[2]}` : (ts || '');
};
const displayDate = (iso, empty = '—') => formatDay(iso) || empty;
// Short calendar label for vivid metric chips — "11 Dec".
const formatDayShort = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '').trim());
  if (!m) return '';
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}`;
};
/** Whole days from appToday to iso (negative = past). Null when either date is missing. */
const daysFromToday = (iso) => {
  const target = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '').trim());
  const today = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(appToday || '').trim());
  if (!target || !today) return null;
  const t = Date.UTC(+target[1], +target[2] - 1, +target[3]);
  const n = Date.UTC(+today[1], +today[2] - 1, +today[3]);
  return Math.round((t - n) / 86400000);
};
const daysRemainingLabel = (iso) => {
  const d = daysFromToday(iso);
  if (d == null) return '';
  if (d < 0) return `${Math.abs(d)} day${Math.abs(d) === 1 ? '' : 's'} overdue`;
  if (d === 0) return 'Due today';
  return `${d} day${d === 1 ? '' : 's'} remaining`;
};

// Authority lead period: recommend Renewal Due = Validity Expiry − lead (days or calendar months).
const DEFAULT_LEAD_PERIOD = 90;
const DEFAULT_LEAD_UNIT = 'days';
const shiftIsoDate = (iso, amount, unit) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || '').trim());
  if (!m || !amount) return '';
  const dt = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  if (unit === 'months') dt.setMonth(dt.getMonth() - Number(amount));
  else dt.setDate(dt.getDate() - Number(amount));
  const yy = dt.getFullYear();
  const mm = String(dt.getMonth() + 1).padStart(2, '0');
  const dd = String(dt.getDate()).padStart(2, '0');
  return `${yy}-${mm}-${dd}`;
};
const recommendedRenewalDue = (expiryIso, leadValue, leadUnit) => {
  const value = leadValue === '' || leadValue == null ? DEFAULT_LEAD_PERIOD : Number(leadValue);
  if (!expiryIso || !Number.isFinite(value) || value < 1) return '';
  return shiftIsoDate(expiryIso, value, leadUnit || DEFAULT_LEAD_UNIT);
};
const leadPeriodLabel = (value, unit) => {
  if (value == null || value === '') return `${DEFAULT_LEAD_PERIOD} days`;
  const n = Number(value);
  const u = unit === 'months' ? (n === 1 ? 'month' : 'months') : (n === 1 ? 'day' : 'days');
  return `${n} ${u}`;
};

// Colour hierarchy helpers — rose/orange/amber pull the eye before labels are read.
// brand = intentional primary action; emerald = done; slate = quiet secondary.
const TONE_RAIL = {
  critical: 'tone-rail-critical',
  attention: 'tone-rail-attention',
  watch: 'tone-rail-watch',
  flow: 'tone-rail-flow',
  done: 'tone-rail-done',
};
const urgencyRail = (badge) => (
  badge === 'danger' ? TONE_RAIL.critical
    : badge === 'warning' ? TONE_RAIL.attention
      : badge === 'watch' ? TONE_RAIL.watch
        : TONE_RAIL.flow
);
const daysRail = (daysLeft) => {
  if (daysLeft == null) return '';
  if (daysLeft < 0) return TONE_RAIL.critical;
  if (daysLeft <= 7) return TONE_RAIL.critical;
  if (daysLeft <= 15) return TONE_RAIL.watch;
  return TONE_RAIL.flow;
};
const priorityRail = (priority, { overdue = false } = {}) => {
  if (overdue || priority === 'Critical') return TONE_RAIL.critical;
  if (priority === 'High') return TONE_RAIL.attention;
  if (priority === 'Medium') return TONE_RAIL.watch;
  return '';
};
const btnPrimary = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs shadow-sm btn-primary transition';
const btnSecondary = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs btn-secondary transition';
const btnDanger = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs shadow-sm btn-danger transition';
const btnGhost = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs btn-ghost transition';
const btnStatus = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs btn-status transition';
const btnView = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs btn-view transition';
const btnSuccess = 'inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs shadow-sm btn-success transition';
const btnCompact = 'btn-compact';
/** Close overlays when the pointer presses the dimmed backdrop (not the panel). */
const backdropClose = (onClose) => (e) => {
  if (e.target === e.currentTarget) onClose();
};
// City chosen in the Legal Manager header toggle (null = every city the user is assigned to).
// Sent on every API call so the server returns only that city's records.
let activeCityScope = null;
const setActiveCityScope = (code) => { activeCityScope = code && code !== 'ALL' ? code : null; };
const nativeFetch = window.fetch.bind(window);
window.fetch = (input, init = {}) => {
  const url = typeof input === 'string' ? input : input.url;
  const sameOrigin = typeof url === 'string' && url.startsWith('/') && !url.startsWith('//');
  const method = (init.method || 'GET').toUpperCase();
  if (sameOrigin && csrfToken && method !== 'GET' && method !== 'HEAD') {
    const headers = new Headers(init.headers || {});
    headers.set('X-CSRF-Token', csrfToken);
    init = { ...init, headers };
  }
  if (sameOrigin && activeCityScope && url.startsWith('/api/')) {
    const headers = new Headers(init.headers || {});
    headers.set('X-CSCD-City', activeCityScope);
    init = { ...init, headers };
  }
  return nativeFetch(input, init).then((res) => {
    // A 401 from any data call means the session ended (idle timeout, sign-out elsewhere).
    if (res.status === 401 && sameOrigin && !url.startsWith('/api/auth/')) {
      window.dispatchEvent(new Event('cscd:session-expired'));
    }
    return res;
  });
};

// What each role may do. These only decide which buttons are shown; the server enforces the
// same rules (auth.py ACCESS_RULES) and is the authority.
const isPrivilegedRole = (user) => user && user.role === 'Legal Manager';
const canCreateProject = (user) => isPrivilegedRole(user);
// Left over from the removed header city switcher; cleared on load.
const CITY_FILTER_STORAGE_KEY = 'cscd_admin_city_filter';
const CITY_FILTER_OPTIONS = [
  { code: 'ALL', label: 'All' },
  { code: 'HYDERABAD', label: 'Hyderabad' },
  { code: 'BANGALORE', label: 'Bangalore' },
];
/** City choices limited to the cities this user is assigned to ("All" only when there are several). */
const cityOptionsFor = (user) => {
  const held = (user && user.city_groups) || [];
  return CITY_FILTER_OPTIONS.filter(o => (o.code === 'ALL' ? held.length > 1 : held.includes(o.code)));
};
// Shown instead of hiding the button, so a user who cannot register projects is told why.
const addProjectDeniedReason = (user) => canCreateProject(user) ? null :
  'Only a Legal Manager can register new projects.';
const canCreateApproval = (user) => !!user;
// Reports are Legal Manager only (server REPORT_VIEWERS).
const canViewReports = (user) => isPrivilegedRole(user);
// Legal Manager may edit a project, including its stage.
const canEditProject = (user) => isPrivilegedRole(user);
// All Approvals is Legal Manager only; My Assigned is Legal Executive only.
const canViewAllApprovals = (user) => isPrivilegedRole(user);
const canViewMyAssigned = (user) => !!(user && user.role === 'Legal Executive');

// The nine approval statuses, in workflow order. Every screen shows a status by exactly this name
// (never "Docs Pending", "Ready" or "Clarification"), and "Open" / "Closed" always mean the groups below.
const APPROVAL_STATUSES = ['Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review',
  'Clarification Required', 'Approved', 'Rejected', 'Expired'];
const CLOSED_STATUSES = ['Approved', 'Rejected', 'Expired'];
const OPEN_STATUSES = APPROVAL_STATUSES.filter(s => !CLOSED_STATUSES.includes(s));
const isClosedStatus = (status) => CLOSED_STATUSES.includes(status);

// What each project stage means. Keep in step with PROJECT_STAGE_MEANINGS in app.py.
const PROJECT_STAGE_INFO = {
  'Planning': 'Concept, land, design and approval strategy are being prepared. Statutory applications are not yet under way.',
  'Statutory Clearance': 'The sanctions needed to start building (layout, building permit, RERA registration, fire, environmental, aviation and similar NOCs) are being applied for or are awaiting decisions.',
  'Under Construction': 'Building work is under way. Ongoing approvals, renewals and compliance filings continue alongside.',
  'Finishing Stage': 'The structure is complete and finishing work is in progress. Completion-stage approvals (final fire NOC, utility connections, occupancy certificate) are being obtained.',
  'Handover': 'Completion approvals are in hand and units are being handed over to buyers. Post-completion compliance and renewals remain.'
};
const sameUserId = (a, b) => a != null && b != null && Number(a) === Number(b);

// Legal Managers may change any approval; a Legal Executive only their assigned cases.
// IDs are compared numerically so string/number mismatches from JSON do not hide the Status button.
const canModifyApproval = (user, approval) => {
  if (!user || !approval) return false;
  if (isPrivilegedRole(user)) return true;
  if (user.role !== 'Legal Executive') return false;
  if (sameUserId(approval.assigned_to_id, user.id)) return true;
  if (Array.isArray(approval.assigned_to_ids)
      && approval.assigned_to_ids.some((id) => sameUserId(id, user.id))) return true;
  if (Array.isArray(approval.assignees)
      && approval.assignees.some((a) => sameUserId(a.id, user.id))) return true;
  return false;
};

/** Primary record title — approval type / document name. */
const recordTitleClass = 'text-[13px] sm:text-sm font-bold text-slate-950 leading-snug tracking-tight';
/** Secondary line — project name under a record (clearly subordinate, still readable). */
const recordProjectClass = 'text-[12px] font-semibold text-slate-700 mt-0.5 truncate';
/** Dates — high-contrast mono so deadlines scan without effort. */
const recordDateClass = 'font-mono text-[12px] font-bold text-slate-900 tabular-nums';
const recordDateMutedClass = 'font-mono text-[11px] font-semibold text-slate-700 tabular-nums';
/** Shared column-header chrome for data tables. */
const tableHeaderClass = 'cscd-th bg-slate-100 text-slate-800 font-bold uppercase tracking-wide text-[11px] border-b-2 border-slate-300';
const tableThClass = 'py-3 px-3';
const tableBodyClass = 'cscd-tbody divide-y divide-slate-200/80 text-[13px] text-slate-800';
const tableRowClass = 'cscd-row hover:bg-brand-50/40 transition';
/** Section / panel titles and field labels — consistent prominence app-wide. */
const sectionTitleClass = 'text-sm font-bold text-slate-950 tracking-tight';
const sectionSubClass = 'text-[12px] font-medium text-slate-600';
const fieldLabelClass = 'text-[11px] font-bold uppercase tracking-wide text-slate-600';

// ============================================================================
// 0a. BRANDING
// Official marks: light-bg lockup (black type) and dark-bg lockup (white type) for the charcoal sidebar.
// ============================================================================
const COMPANY_NAME = 'My Home Group';
const APP_FULL_NAME = 'Legal Approval Management System';

const BRAND_LOGO_SRC = '/static/img/my-home-group-logo.png';
const BRAND_LOGO_DARK_SRC = '/static/img/my-home-group-logo-dark.png';

function BrandLogo({ onDark = false, size = 'md' }) {
  const [failed, setFailed] = useState(false);
  const src = onDark ? BRAND_LOGO_DARK_SRC : BRAND_LOGO_SRC;
  const height =
    size === 'lg' ? 'h-24 w-auto' :
    size === 'auth' ? 'h-12 w-auto' :
    size === 'sidebar' ? 'h-10 w-auto max-w-[9.5rem]' :
    size === 'mark' ? 'h-8 w-8 object-contain object-left' :
    (onDark ? 'h-10 w-auto' : 'h-10 w-auto');
  const image = failed ? (
    <span className={`font-extrabold tracking-tight leading-none px-1 ${onDark ? 'text-white' : 'text-slate-900'}`}>
      <span className="block text-base">MY HOME</span>
      <span className="block text-base">GROUP</span>
    </span>
  ) : (
    <img src={src} alt={COMPANY_NAME} onError={() => setFailed(true)} draggable="false"
         className={height} />
  );
  return (
    <span className="inline-flex items-center select-none flex-shrink-0"
          data-testid="brand-logo" role="img" aria-label={COMPANY_NAME}>
      {image}
    </span>
  );
}

/** Official logo files under /static/img/authorities/ — never invent or animate marks. */
const AUTHORITY_LOGO_FILES = {
  AAI: 'aai.png',
  IRRIGATION: 'irrigation.png',
  SEIAA: 'seiaa.png',
  FIRE: 'fire.png',
  HMDA: 'hmda.png',
  TG_RERA: 'rera.png',
  TSPCB: 'tspcb.png',
};

function resolveAuthorityCode(code, name) {
  const raw = (code || '').toString().trim().toUpperCase();
  if (raw && AUTHORITY_LOGO_FILES[raw]) return raw;
  if (raw === 'CUSTOM') return raw;
  const n = (name || '').toString().toLowerCase();
  if (!n) return raw || '';
  if (n.includes('airport') || n === 'aai' || n.includes('nocas')) return 'AAI';
  if (n.includes('irrigation') || n.includes('cad')) return 'IRRIGATION';
  if (n.includes('seiaa') || n.includes('moef') || n.includes('environment impact')) return 'SEIAA';
  if (n.includes('fire')) return 'FIRE';
  if (n.includes('hmda') || n.includes('metropolitan development')) return 'HMDA';
  if (n.includes('rera')) return 'TG_RERA';
  if (n.includes('tspcb') || n.includes('pollution')) return 'TSPCB';
  return raw || '';
}

function authorityLogoFile(code, name) {
  return AUTHORITY_LOGO_FILES[resolveAuthorityCode(code, name)] || null;
}

/** Circular logo mark — asset fills the circle; name stays in the tooltip. */
function AuthorityMark({ code, name, className = 'w-14 h-14' }) {
  const resolved = resolveAuthorityCode(code, name);
  const file = authorityLogoFile(resolved, name);
  const label = name || resolved || code || '';
  if (!file) {
    const isCustom = resolved === 'CUSTOM';
    const words = (label || '?').split(/\s+/).filter(Boolean);
    const initials = (words.length > 1 ? words[0][0] + words[1][0] : (label || '?').slice(0, 2)).toUpperCase();
    return (
      <span
        className={`inline-flex items-center justify-center rounded-full text-xs font-bold flex-shrink-0 ${
          isCustom
            ? 'border border-violet-200 bg-violet-100 text-violet-700'
            : 'border border-slate-200 bg-slate-100 text-slate-600'
        } ${className}`}
        title={label}
        aria-label={label || undefined}
        data-testid="authority-mark-fallback"
        data-authority-code={resolved || undefined}
      >
        {initials}
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center justify-center rounded-full bg-white ring-1 ring-slate-200/90 overflow-hidden flex-shrink-0 shadow-sm ${className}`}
      title={label}
      data-testid="authority-mark"
      data-authority-code={resolved}
    >
      <img
        src={`/static/img/authorities/${file}`}
        alt={label}
        className="w-full h-full object-contain p-0.5"
        draggable="false"
      />
    </span>
  );
}

/**
 * Authority identity as a circular logo (name only in the tooltip).
 * Use everywhere an authority is shown in the SPA (tables, lists, drawer, directory).
 */
function AuthorityLabel({
  code,
  name,
  size = 'sm',
  className = '',
  nameClassName = '',
  showName = false,
  title,
}) {
  const resolved = resolveAuthorityCode(code, name);
  const label = name || resolved || code || 'Authority';
  const markSize = size === 'lg' ? 'w-[4.5rem] h-[4.5rem]' : size === 'md' ? 'w-[3.75rem] h-[3.75rem]' : size === 'xs' ? 'w-12 h-12' : 'w-14 h-14';
  const textSize = size === 'lg' ? 'text-sm' : size === 'xs' ? 'text-[11px]' : 'text-[12px]';
  return (
    <span
      className={`inline-flex items-center gap-2 min-w-0 max-w-full align-middle ${className}`}
      title={title || label}
      data-testid="authority-label"
      data-authority-code={resolved || undefined}
    >
      <AuthorityMark code={resolved} name={label} className={markSize} />
      {showName && (
        <span className={`font-bold text-slate-900 truncate ${textSize} ${nameClassName}`}>
          {label}
        </span>
      )}
    </span>
  );
}

/** User-defined approval (not one of the seven listed clearances). */
const isCustomApproval = (a) => !!(a && (Number(a.is_custom) === 1 || a.is_custom === true || a.authority_code === 'CUSTOM'));

function CustomApprovalBadge({ className = '' }) {
  return (
    <span
      className={`inline-flex items-center shrink-0 rounded-full bg-violet-100 text-violet-700 ring-1 ring-violet-200 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wide ${className}`}
      title="Custom approval — not in the standard list"
      data-testid="custom-approval-badge"
    >
      Custom
    </span>
  );
}

const STATUS_PIE_COLORS = {
  'Draft': '#94a3b8',
  'Documents Pending': '#f59e0b',
  'Ready for Submission': '#0ea5e9',
  'Submitted': '#86efac',
  'Under Review': '#eab308',
  'Clarification Required': '#f97316',
  'Approved': '#16a34a',
  'Rejected': '#e11d48',
  'Expired': '#dc2626',
};

// New approvals start in prep only — Submitted/Approved require docs + manager sign-off.
const CREATE_STATUSES = ['Documents Pending', 'Ready for Submission'];
const OPEN_RENEWAL_STATUSES = ['Initiated', 'Submitted', 'Under Review', 'Clarification Required'];
const AUTHORITY_PIE_COLORS = ['#334155', '#0ea5e9', '#10b981', '#f59e0b', '#8b5cf6', '#64748b', '#14b8a6', '#6366f1', '#84cc16'];

function _piePoint(cx, cy, r, angleDeg) {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
}

function _pieSlicePath(cx, cy, r, startAngle, endAngle) {
  const sweep = Math.min(Math.max(endAngle - startAngle, 0), 359.999);
  const end = startAngle + sweep;
  const start = _piePoint(cx, cy, r, end);
  const finish = _piePoint(cx, cy, r, startAngle);
  const large = sweep > 180 ? 1 : 0;
  return `M ${cx} ${cy} L ${start.x} ${start.y} A ${r} ${r} 0 ${large} 0 ${finish.x} ${finish.y} Z`;
}

function PieChart({ slices, size = 160, emptyLabel = 'No data', onSliceClick }) {
  const [hover, setHover] = useState(null);
  const total = slices.reduce((sum, s) => sum + (Number(s.value) || 0), 0);
  if (!total) {
    return (
      <div className="flex items-center justify-center text-xs text-slate-400" style={{ width: size, height: size }}>
        {emptyLabel}
      </div>
    );
  }

  const cx = size / 2;
  const cy = size / 2;
  const r = size / 2 - 1;
  let angle = 0;
  const arcs = slices
    .filter(s => (Number(s.value) || 0) > 0)
    .map((s, idx) => {
      const value = Number(s.value) || 0;
      const sweep = (value / total) * 360;
      const startAngle = angle;
      const endAngle = angle + sweep;
      angle = endAngle;
      const mid = startAngle + sweep / 2;
      const tip = _piePoint(cx, cy, r * 0.62, mid);
      return { ...s, value, pct: Math.round((value / total) * 100), startAngle, endAngle, tip, idx };
    });

  const clickable = typeof onSliceClick === 'function';

  return (
    <div className="relative flex-shrink-0" style={{ width: size, height: size }} data-testid="pie-chart">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="drop-shadow-sm">
        {arcs.map((arc) => (
          <path
            key={`${arc.label}-${arc.idx}`}
            d={_pieSlicePath(cx, cy, r, arc.startAngle, arc.endAngle)}
            fill={arc.color}
            stroke="#fff"
            strokeWidth="1.5"
            className={clickable ? 'cursor-pointer transition-opacity hover:opacity-90' : ''}
            role={clickable ? 'button' : 'presentation'}
            tabIndex={clickable ? 0 : undefined}
            aria-label={`${arc.label}: ${arc.value} (${arc.pct}%)`}
            onMouseEnter={() => setHover(arc)}
            onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(arc)}
            onBlur={() => setHover(null)}
            onClick={() => clickable && onSliceClick(arc)}
            onKeyDown={(e) => {
              if (!clickable) return;
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onSliceClick(arc);
              }
            }}
          />
        ))}
      </svg>
      {hover && (
        <div
          className="pointer-events-none absolute z-10 px-2.5 py-1.5 rounded-md bg-slate-900 text-white text-[11px] shadow-lg whitespace-nowrap"
          style={{
            left: Math.min(Math.max(hover.tip.x, 8), size - 8),
            top: Math.min(Math.max(hover.tip.y, 8), size - 8),
            transform: 'translate(-50%, -120%)',
          }}
          data-testid="pie-chart-tooltip"
        >
          <div className="font-semibold">{hover.label}</div>
          <div className="text-slate-300 font-mono">{hover.value} · {hover.pct}%</div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 0b. AUTH SCREENS (welcome, sign-in, register, verify Gmail, onboarding) AND SESSION GATE
// ============================================================================
const authInputClass = 'auth-field';

function AuthShell({ children, wide = false, embeddedBrand = false }) {
  return (
    <div className="auth-backdrop">
      <div className={`w-full ${wide ? 'max-w-lg' : 'max-w-[420px]'}`}>
        {!embeddedBrand && (
          <div className="flex flex-col items-center gap-2 mb-6">
            <BrandLogo size="lg" />
            <div className="text-sm font-semibold text-slate-800">{COMPANY_NAME}</div>
            <div className="text-xs text-slate-500">Legal Approval Management System</div>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}

function AuthBrandHeader({ subtitle = 'Sign in to your account' }) {
  return (
    <div className="text-center mb-4">
      <div className="flex justify-center mb-2">
        <BrandLogo size="auth" />
      </div>
      <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-slate-400">{COMPANY_NAME}</p>
      <h1 className="mt-1 text-[1.3rem] font-extrabold tracking-tight text-slate-900 leading-tight">{APP_FULL_NAME}</h1>
      <div className="auth-accent-line" aria-hidden="true" />
      <p className="mt-2 text-sm text-slate-500 font-medium">{subtitle}</p>
    </div>
  );
}

function AuthAlert({ tone = 'error', children, testId }) {
  const styles = {
    error: 'bg-rose-50 border-rose-300 text-rose-800 tone-card-critical',
    info: 'bg-blue-50 border-blue-200 text-blue-800 tone-card-flow',
    ok: 'bg-emerald-50 border-emerald-200 text-emerald-800 tone-card-done',
  }[tone];
  return (
    <div className={`p-2.5 rounded-lg border text-xs flex items-start gap-2 ${styles}`} role={tone === 'error' ? 'alert' : 'status'} data-testid={testId}>
      {tone === 'error' && <Icon name="alertTriangle" className="w-4 h-4 flex-shrink-0 mt-px" />}
      <span>{children}</span>
    </div>
  );
}

function WelcomePage({ onSignIn, onRegister }) {
  // Kept for tests / deep-links; the default auth entry is the login card.
  return (
    <AuthShell embeddedBrand>
      <div className="auth-card p-8 space-y-5" data-testid="welcome-page">
        <AuthBrandHeader subtitle="Welcome back" />
        <div className="space-y-3">
          <button type="button" onClick={onSignIn} data-testid="welcome-signin" className="auth-btn-primary">
            Sign in
          </button>
          <button type="button" onClick={onRegister} data-testid="welcome-register" className="auth-btn-secondary">
            Create an account with Gmail
          </button>
        </div>
        <p className="text-[11px] text-slate-400 text-center">
          Sign up with your Gmail as Legal Executive or Legal Manager.
        </p>
      </div>
    </AuthShell>
  );
}

function LoginPage({ notice, onLoggedIn, onRegister, initialUsername = '', initialPortal = 'user' }) {
  // Two sign-in tunnels: user (Legal Executive) and manager (Legal Manager).
  const [portal, setPortal] = useState(initialPortal === 'manager' ? 'manager' : 'user');
  const [username, setUsername] = useState(initialUsername);
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [unverifiedEmail, setUnverifiedEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const isManagerPortal = portal === 'manager';

  const switchPortal = (next) => {
    setPortal(next);
    setPassword('');
    setShowPassword(false);
    setError('');
    setUnverifiedEmail('');
    requestAnimationFrame(() => {
      const el = document.getElementById('login-username');
      if (el) el.focus();
    });
  };

  const submit = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    if (!username.trim() || !password) {
      setError(isManagerPortal
        ? 'Enter your manager email (or username) and password.'
        : 'Enter your email (or username) and password.');
      return;
    }
    submittingRef.current = true;
    setSubmitting(true);
    setError('');
    setUnverifiedEmail('');
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim(), password, portal })
      });
      let body = null;
      try { body = await res.json(); } catch (_) { /* non-JSON error page */ }
      if (body && body.code === 'email_unverified') {
        setUnverifiedEmail(body.email || username.trim());
        setError(body.error);
        setPassword('');
        return;
      }
      if (body && body.code === 'wrong_portal') {
        setError(body.error || 'Use the other sign-in portal for this account.');
        setPassword('');
        return;
      }
      if (!res.ok || !body || !body.user) {
        setError((body && body.error) || `Sign-in failed (HTTP ${res.status}).`);
        setPassword('');
        return;
      }
      onLoggedIn(body);
    } catch (err) {
      setError('Could not reach the server. Check that the application is running and try again.');
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  const goRegister = () => onRegister && onRegister({ screen: 'register' });

  return (
    <AuthShell embeddedBrand>
      <form
        onSubmit={submit}
        className="auth-card px-7 pt-7 pb-6 space-y-4 flex flex-col"
        noValidate
        data-testid="login-page"
        data-portal={portal}
      >
        <AuthBrandHeader subtitle={isManagerPortal ? 'Manager sign-in' : 'Sign in to your account'} />

        {(notice || error || unverifiedEmail) && (
          <div className="space-y-2">
            {notice && !error && <AuthAlert tone="info" testId="login-notice">{notice}</AuthAlert>}
            {error && <AuthAlert testId="login-error">{error}</AuthAlert>}
            {unverifiedEmail && (
              <button type="button" data-testid="login-goto-verify"
                      onClick={() => onRegister && onRegister({ screen: 'verify', email: unverifiedEmail })}
                      className="w-full text-xs font-semibold text-auth-blue underline">
                Enter verification code
              </button>
            )}
          </div>
        )}

        <div className="space-y-3.5">
          <div>
            <label htmlFor="login-username" className="block text-sm font-bold text-slate-700 mb-1">
              {isManagerPortal ? 'Manager email' : 'Email'}
            </label>
            <input id="login-username" type="text" autoFocus autoComplete="username" autoCapitalize="none"
                   spellCheck={false} maxLength={254} value={username} onChange={(e) => setUsername(e.target.value)}
                   placeholder={isManagerPortal ? 'manager@myhomegroup.com' : 'you@gmail.com'}
                   className={authInputClass} />
          </div>
          <div>
            <label htmlFor="login-password" className="block text-sm font-bold text-slate-700 mb-1">Password</label>
            <div className="relative">
              <input id="login-password" type={showPassword ? 'text' : 'password'} autoComplete="current-password"
                     maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)}
                     className={`${authInputClass} pr-11`} />
              <button type="button" tabIndex={-1} aria-label={showPassword ? 'Hide password' : 'Show password'}
                      onClick={() => setShowPassword(v => !v)}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 p-0.5">
                <Icon name={showPassword ? 'eyeOff' : 'eye'} className="w-5 h-5" />
              </button>
            </div>
          </div>
        </div>

        <button type="submit" disabled={submitting} className="auth-btn-primary">
          {submitting ? 'Signing in...' : 'Sign in'}
        </button>

        <div className="space-y-3 pt-1">
          <div className="relative py-0.5">
            <div className="absolute inset-0 flex items-center" aria-hidden="true">
              <div className="w-full border-t border-slate-200" />
            </div>
            <div className="relative flex justify-center">
              <span className="bg-white px-3 text-xs font-medium text-slate-400">or</span>
            </div>
          </div>

          {isManagerPortal ? (
            <button type="button" onClick={() => switchPortal('user')} className="auth-btn-secondary"
                    data-testid="login-as-user">
              Sign in as User
            </button>
          ) : (
            <button type="button" onClick={() => switchPortal('manager')} className="auth-btn-secondary"
                    data-testid="login-as-manager">
              Sign in as Manager
            </button>
          )}

          <p className="text-center text-sm text-slate-500">
            {isManagerPortal ? (
              <>Need an executive account?{' '}
                <button type="button" onClick={goRegister} data-testid="login-create-account"
                        className="font-bold text-auth-blue hover:text-auth-blueDark hover:underline">
                  Register
                </button>
              </>
            ) : (
              <>New to this platform?{' '}
                <button type="button" onClick={goRegister} data-testid="login-create-account"
                        className="font-bold text-auth-blue hover:text-auth-blueDark hover:underline">
                  Register
                </button>
              </>
            )}
          </p>
        </div>
      </form>
    </AuthShell>
  );
}

function RegisterPage({ onBack, onRegistered }) {
  const [form, setForm] = useState({
    name: '', email: '', username: '', phone: '', role: 'Legal Executive', city: '',
    password: '', confirm_password: '',
  });
  const [fields, setFields] = useState({});
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setFields({});
    setSubmitting(true);
    try {
      const res = await fetch('/api/auth/register', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(form),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setFields(body.fields || {});
        setError(body.error || `Registration failed (HTTP ${res.status}).`);
        return;
      }
      onRegistered({ email: body.email, username: body.username, role: body.role, debugCode: body.debug_verification_code });
    } catch (err) {
      setError('Could not reach the server. Try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const field = (id, label, props = {}) => (
    <div>
      <label htmlFor={id} className="block text-xs font-bold text-slate-700 mb-1">{label}</label>
      <input id={id} className={authInputClass} value={form[props.name || id.replace('reg-', '')]} onChange={set(props.name || id.replace('reg-', ''))} {...props} />
      {fields[props.name || id.replace('reg-', '')] && (
        <p className="mt-1 text-[11px] text-red-600">{fields[props.name || id.replace('reg-', '')]}</p>
      )}
    </div>
  );

  return (
    <AuthShell wide embeddedBrand>
      <form onSubmit={submit} className="auth-card p-7 space-y-3" noValidate data-testid="register-page">
        <AuthBrandHeader subtitle="Create your account" />
        <p className="text-xs text-slate-500 -mt-3 text-center">Register with your Gmail as Legal Executive or Legal Manager.</p>
        {error && <AuthAlert testId="register-error">{error}</AuthAlert>}
        {field('reg-name', 'Full name', { autoFocus: true, maxLength: 100, autoComplete: 'name' })}
        {field('reg-email', 'Gmail address', { type: 'email', maxLength: 254, autoComplete: 'email', placeholder: 'you@gmail.com' })}
        {field('reg-username', 'Username', { maxLength: 64, autoComplete: 'username', autoCapitalize: 'none', spellCheck: false })}
        <div>
          <label htmlFor="reg-role" className="block text-xs font-bold text-slate-700 mb-1">Role</label>
          <select id="reg-role" data-testid="register-role" className={authInputClass} value={form.role} onChange={set('role')}>
            <option value="Legal Executive">Legal Executive — work on assigned approvals</option>
            <option value="Legal Manager">Legal Manager — supervise clearances and sign-off</option>
          </select>
          {fields.role && <p className="mt-1 text-[11px] text-red-600">{fields.role}</p>}
        </div>
        <div>
          <label htmlFor="reg-city" className="block text-xs font-bold text-slate-700 mb-1">Location</label>
          <select id="reg-city" data-testid="register-city" className={authInputClass} value={form.city} onChange={set('city')} required>
            <option value="" disabled>Select the location you work in</option>
            <option value="HYDERABAD">Hyderabad</option>
            <option value="BANGALORE">Bangalore</option>
          </select>
          {fields.city
            ? <p className="mt-1 text-[11px] text-red-600">{fields.city}</p>
            : <p className="mt-1 text-[11px] text-slate-500">You will only see projects and approvals for this location.</p>}
        </div>
        {field('reg-phone', 'Phone (optional)', { maxLength: 30, autoComplete: 'tel' })}
        {field('reg-password', 'Password', { type: 'password', maxLength: 128, autoComplete: 'new-password', name: 'password' })}
        {field('reg-confirm_password', 'Confirm password', { type: 'password', maxLength: 128, autoComplete: 'new-password', name: 'confirm_password' })}
        <p className="text-[11px] text-slate-500">Password must be at least 10 characters. A 6-digit code will be emailed to your Gmail.</p>
        <button type="submit" disabled={submitting} className="auth-btn-primary">
          {submitting ? 'Creating account...' : 'Create account'}
        </button>
        <button type="button" onClick={onBack} className="w-full text-sm text-slate-500 hover:text-slate-800 py-1">
          ← Back to sign in
        </button>
      </form>
    </AuthShell>
  );
}

function VerifyEmailPage({ email, debugCode, onVerified, onBack }) {
  const [code, setCode] = useState(debugCode || '');
  const [error, setError] = useState('');
  const [info, setInfo] = useState(debugCode ? 'Development mode: the code is shown because SMTP email is disabled.' : '');
  const [submitting, setSubmitting] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    try {
      const res = await fetch('/api/auth/verify-email', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, code: code.trim() }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(body.error || 'Verification failed.');
        return;
      }
      onVerified({ email, message: body.message });
    } catch (err) {
      setError('Could not reach the server.');
    } finally {
      setSubmitting(false);
    }
  };

  const resend = async () => {
    setError('');
    setInfo('');
    try {
      const res = await fetch('/api/auth/resend-verification', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(body.error || 'Could not resend the code.');
        return;
      }
      if (body.debug_verification_code) setCode(body.debug_verification_code);
      setInfo(body.message || 'A new code has been sent.');
    } catch (err) {
      setError('Could not reach the server.');
    }
  };

  return (
    <AuthShell embeddedBrand>
      <form onSubmit={submit} className="auth-card p-7 space-y-4" noValidate data-testid="verify-email-page">
        <AuthBrandHeader subtitle="Verify your Gmail" />
        <p className="text-xs text-slate-500 -mt-3 text-center">We sent a 6-digit code to <strong>{email}</strong>.</p>
        {error && <AuthAlert testId="verify-error">{error}</AuthAlert>}
        {info && <AuthAlert tone="info">{info}</AuthAlert>}
        <div>
          <label htmlFor="verify-code" className="block text-xs font-bold text-slate-700 mb-1">Verification code</label>
          <input id="verify-code" inputMode="numeric" pattern="[0-9]*" maxLength={6} autoFocus
                 value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                 className={`${authInputClass} tracking-[0.35em] text-center text-lg font-mono`} />
        </div>
        <button type="submit" disabled={submitting || code.length !== 6} className="auth-btn-primary">
          {submitting ? 'Verifying...' : 'Verify and continue'}
        </button>
        <div className="flex items-center justify-between text-sm">
          <button type="button" onClick={onBack} className="text-slate-500 hover:text-slate-800">← Back</button>
          <button type="button" onClick={resend} className="font-semibold text-auth-blue hover:underline" data-testid="resend-code">
            Resend code
          </button>
        </div>
      </form>
    </AuthShell>
  );
}

function OnboardingPage({ user, onDone, onSignOut }) {
  const [step, setStep] = useState(0);
  const [phone, setPhone] = useState(user.phone || '');
  const [department, setDepartment] = useState(user.department || 'Legal & Regulatory Compliance');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const steps = ['Welcome', 'Your profile', 'How it works', 'Ready'];

  const finish = async () => {
    setSaving(true);
    setError('');
    try {
      const res = await fetch('/api/auth/complete-onboarding', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken || '' },
        body: JSON.stringify({ phone, department }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(body.error || 'Could not finish onboarding.');
        setSaving(false);
        return;
      }
      onDone(body.user || { ...user, onboarding_completed: true, phone, department });
    } catch (err) {
      setError('Could not reach the server.');
      setSaving(false);
    }
  };

  return (
    <AuthShell wide embeddedBrand>
      <div className="auth-card p-7 space-y-5" data-testid="onboarding-page">
        <AuthBrandHeader subtitle={`Hi, ${user.name.split(' ')[0]}`} />
        <div className="flex gap-1">
          {steps.map((label, i) => (
            <div key={label} className={`h-1.5 flex-1 rounded-full ${i <= step ? 'bg-auth-blue' : 'bg-slate-200'}`} title={label} />
          ))}
        </div>
        {error && <AuthAlert>{error}</AuthAlert>}
        {step === 0 && (
          <div className="space-y-3" data-testid="onboarding-welcome">
            <h1 className="text-xl font-bold text-slate-900">Welcome, {user.name.split(' ')[0]}</h1>
            <p className="text-sm text-slate-600">
              You are signed in as <strong>{user.role}</strong>. This short guide sets up your
              profile and shows where work happens in the app.
            </p>
            <ul className="text-xs text-slate-600 space-y-1 list-disc pl-4">
              {user.role === 'Legal Manager' && (
                <>
                  <li>Assign work and supervise statutory clearances</li>
                  <li>Review and sign off approvals before submission</li>
                  <li>Decide expedite requests and track deadlines</li>
                  <li>Manage users, roles and the full audit history</li>
                  <li>Run reports and reminder checks</li>
                </>
              )}
              {user.role === 'Legal Executive' && (
                <>
                  <li>Update approvals assigned to you</li>
                  <li>Upload documents and track deadlines</li>
                  <li>Request expedites and file renewals</li>
                </>
              )}
            </ul>
          </div>
        )}
        {step === 1 && (
          <div className="space-y-3" data-testid="onboarding-profile">
            <h1 className="text-lg font-bold text-slate-900">Confirm your profile</h1>
            <p className="text-xs text-slate-500">These details appear on assignments and notifications.</p>
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Gmail</label>
              <input className={authInputClass} value={user.email || ''} disabled />
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Department</label>
              <input className={authInputClass} value={department} onChange={(e) => setDepartment(e.target.value)} maxLength={100} />
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Phone</label>
              <input className={authInputClass} value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={30} />
            </div>
          </div>
        )}
        {step === 2 && (
          <div className="space-y-3" data-testid="onboarding-tour">
            <h1 className="text-lg font-bold text-slate-900">Where to work</h1>
            <div className="space-y-2 text-xs text-slate-600">
              {[
                ['Overview', 'Dashboard of open, overdue and upcoming clearances'],
                ['My Assigned', 'Approvals that need your action'],
                ['Deadlines & Renewals', 'Official dates and certificate renewals'],
                ['Notifications', 'In-app and email reminders for due dates'],
              ].map(([title, copy]) => (
                <div key={title} className="rounded-lg border border-slate-200 px-3 py-2">
                  <div className="font-bold text-slate-800">{title}</div>
                  <div>{copy}</div>
                </div>
              ))}
            </div>
          </div>
        )}
        {step === 3 && (
          <div className="space-y-3 text-center" data-testid="onboarding-ready">
            <h1 className="text-xl font-bold text-slate-900">You are ready</h1>
            <p className="text-sm text-slate-600">Open your workspace to start on assigned statutory clearances.</p>
          </div>
        )}
        <div className="flex items-center justify-between pt-1">
          <button type="button" onClick={onSignOut} className="text-[11px] text-slate-500 hover:text-slate-800">Sign out</button>
          <div className="flex gap-2">
            {step > 0 && step < 3 && (
              <button type="button" onClick={() => setStep(s => s - 1)}
                      className="px-3 py-2 rounded-lg border border-slate-300 text-xs font-semibold text-slate-700">Back</button>
            )}
            {step < 3 ? (
              <button type="button" onClick={() => setStep(s => s + 1)} data-testid="onboarding-next"
                      className="px-4 py-2 rounded-lg bg-auth-blue hover:bg-auth-blueDark text-white text-xs font-semibold">
                Continue
              </button>
            ) : (
              <button type="button" onClick={finish} disabled={saving} data-testid="onboarding-finish"
                      className="px-4 py-2 rounded-lg bg-auth-blue hover:bg-auth-blueDark text-white text-xs font-semibold disabled:opacity-60">
                {saving ? 'Opening...' : 'Open workspace'}
              </button>
            )}
          </div>
        </div>
      </div>
    </AuthShell>
  );
}

function AuthFlow({ notice, onLoggedIn }) {
  const [screen, setScreen] = useState('login'); // login | register | verify | welcome
  const [pendingEmail, setPendingEmail] = useState('');
  const [debugCode, setDebugCode] = useState('');
  const [loginUser, setLoginUser] = useState('');
  const [flash, setFlash] = useState(notice || '');

  if (screen === 'register') {
    return (
      <RegisterPage onBack={() => setScreen('login')}
                    onRegistered={({ email, username, debugCode: code }) => {
                      setPendingEmail(email);
                      setLoginUser(username || email);
                      setDebugCode(code || '');
                      setScreen('verify');
                    }} />
    );
  }
  if (screen === 'verify') {
    return (
      <VerifyEmailPage email={pendingEmail} debugCode={debugCode}
                       onBack={() => setScreen('login')}
                       onVerified={({ email, message }) => {
                         setLoginUser(email);
                         setFlash(message || 'Email verified. Sign in to continue.');
                         setScreen('login');
                       }} />
    );
  }
  if (screen === 'welcome') {
    return (
      <WelcomePage onSignIn={() => { setFlash(notice || ''); setScreen('login'); }}
                   onRegister={() => setScreen('register')} />
    );
  }
  return (
    <LoginPage notice={flash} initialUsername={loginUser} onLoggedIn={onLoggedIn}
               onRegister={({ screen: next, email }) => {
                 if (next === 'verify') { setPendingEmail(email); setScreen('verify'); }
                 else setScreen('register');
               }} />
  );
}

// Deep links from alert emails: http://host/#/approval/123 (also ?approval=123).
const PENDING_APPROVAL_KEY = 'cscd.pendingApprovalId';
const ACTIVE_TAB_KEY = 'cscd.activeTab';
const SELECTED_PROJECT_KEY = 'cscd.selectedProjectId';
const APP_NAV_TABS = [
  'overview', 'projects', 'all-approvals', 'my-approvals', 'documents',
  'deadlines', 'reports', 'notifications', 'audit', 'users-settings',
];

function parseApprovalDeepLink(loc = window.location) {
  const hash = loc.hash || '';
  const fromHash = hash.match(/#\/?approval[/=](\d+)\b/i);
  if (fromHash) return Number(fromHash[1]);
  try {
    const q = new URLSearchParams(loc.search || '').get('approval');
    if (q && /^\d+$/.test(q)) return Number(q);
  } catch (_) { /* ignore */ }
  return null;
}

/** Parse `#/projects`, `#/projects/3`, `#/approval/12`, etc. for refresh-safe navigation. */
function parseAppRoute(loc = window.location) {
  const raw = String(loc.hash || '').replace(/^#\/?/, '').trim();
  if (!raw) return null;
  const approval = raw.match(/^approval[/=](\d+)\b/i);
  if (approval) return { kind: 'approval', approvalId: Number(approval[1]) };
  const project = raw.match(/^projects\/(\d+)\b/i);
  if (project) return { kind: 'project', tab: 'project-profile', projectId: Number(project[1]) };
  const tab = raw.split(/[/?#]/)[0].toLowerCase();
  if (APP_NAV_TABS.includes(tab)) return { kind: 'tab', tab };
  if (tab === 'project-profile') return { kind: 'tab', tab: 'projects' };
  return null;
}

function routeHashFor(tab, projectId) {
  if (tab === 'project-profile' && projectId) return `#/projects/${projectId}`;
  if (tab && APP_NAV_TABS.includes(tab)) return `#/${tab}`;
  if (tab === 'project-profile') return '#/projects';
  return '#/overview';
}

function readStoredNav() {
  try {
    const tab = sessionStorage.getItem(ACTIVE_TAB_KEY);
    const projectRaw = sessionStorage.getItem(SELECTED_PROJECT_KEY);
    const projectId = projectRaw && /^\d+$/.test(projectRaw) ? Number(projectRaw) : null;
    return { tab, projectId };
  } catch (_) {
    return { tab: null, projectId: null };
  }
}

function writeStoredNav(tab, projectId) {
  try {
    if (tab) sessionStorage.setItem(ACTIVE_TAB_KEY, tab);
    if (tab === 'project-profile' && projectId) {
      sessionStorage.setItem(SELECTED_PROJECT_KEY, String(projectId));
    } else {
      sessionStorage.removeItem(SELECTED_PROJECT_KEY);
    }
  } catch (_) { /* ignore */ }
}

function initialNavFromLocation(user) {
  const route = parseAppRoute();
  const stored = readStoredNav();
  let tab = 'overview';
  let projectId = null;

  if (route?.kind === 'project') {
    tab = 'project-profile';
    projectId = route.projectId;
  } else if (route?.kind === 'tab') {
    tab = route.tab;
  } else if (route?.kind === 'approval') {
    // Keep email deep-link; restore prior tab if we have one.
    if (stored.tab === 'project-profile' && stored.projectId) {
      tab = 'project-profile';
      projectId = stored.projectId;
    } else if (stored.tab && (APP_NAV_TABS.includes(stored.tab) || stored.tab === 'project-profile')) {
      tab = stored.tab;
    }
  } else if (stored.tab === 'project-profile' && stored.projectId) {
    tab = 'project-profile';
    projectId = stored.projectId;
  } else if (stored.tab && APP_NAV_TABS.includes(stored.tab)) {
    tab = stored.tab;
  }

  // Role guards — never land on a tab the user cannot open.
  if (tab === 'all-approvals' && !canViewAllApprovals(user)) tab = 'overview';
  if (tab === 'my-approvals' && !canViewMyAssigned(user)) tab = 'overview';
  if (tab === 'reports' && !canViewReports(user)) tab = 'overview';
  if (tab === 'audit' && !canViewAudit(user)) tab = 'overview';
  if (tab === 'users-settings' && !canManageUsers(user)) tab = 'overview';
  if (tab === 'project-profile' && !projectId) tab = 'projects';

  return { tab, projectId };
}

function rememberPendingApproval(id) {
  if (!id) return;
  try { sessionStorage.setItem(PENDING_APPROVAL_KEY, String(id)); } catch (_) { /* ignore */ }
}

function takePendingApproval() {
  let id = parseApprovalDeepLink();
  try {
    const stored = sessionStorage.getItem(PENDING_APPROVAL_KEY);
    if (stored && /^\d+$/.test(stored)) id = id || Number(stored);
    sessionStorage.removeItem(PENDING_APPROVAL_KEY);
  } catch (_) { /* ignore */ }
  return id || null;
}

// Decides between the auth screens and the application. Keyed on the user id, so signing in as
// someone else always starts from a clean application state.
function Root() {
  const [auth, setAuth] = useState({ status: 'loading', user: null, notice: '' });
  const [openApprovalId, setOpenApprovalId] = useState(null);

  const checkSession = async () => {
    setAuth(a => ({ ...a, status: 'loading' }));
    try {
      const res = await fetch('/api/auth/me');
      const body = await res.json();
      if (body.authenticated) {
        csrfToken = body.csrf_token;
        if (body.today) appToday = body.today;
        setOpenApprovalId(takePendingApproval());
        setAuth({ status: 'in', user: body.user, notice: '' });
      } else {
        csrfToken = null;
        const pending = parseApprovalDeepLink();
        if (pending) rememberPendingApproval(pending);
        setAuth({ status: 'out', user: null, notice: '' });
      }
    } catch (err) {
      setAuth({ status: 'error', user: null, notice: '' });
    }
  };

  useEffect(() => {
    const pending = parseApprovalDeepLink();
    if (pending) rememberPendingApproval(pending);
    checkSession();
  }, []);

  useEffect(() => {
    const onExpired = () => {
      csrfToken = null;
      setAuth({ status: 'out', user: null, notice: 'Your session has expired. Please sign in again.' });
    };
    window.addEventListener('cscd:session-expired', onExpired);
    return () => window.removeEventListener('cscd:session-expired', onExpired);
  }, []);

  useEffect(() => {
    const onHash = () => {
      const id = parseApprovalDeepLink();
      if (id) {
        rememberPendingApproval(id);
        if (auth.status === 'in') setOpenApprovalId(id);
      }
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [auth.status]);

  const handleLoggedIn = (body) => {
    csrfToken = body.csrf_token;
    if (body.today) appToday = body.today;
    setOpenApprovalId(takePendingApproval());
    setAuth({ status: 'in', user: body.user, notice: '' });
  };

  const handleLogout = async () => {
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (_) { /* sign out locally regardless */ }
    csrfToken = null;
    setOpenApprovalId(null);
    setAuth({ status: 'out', user: null, notice: 'You have been signed out.' });
  };

  if (auth.status === 'loading') {
    return (
      <div className="flex items-center justify-center min-h-screen text-sm text-slate-500">
        <div className="w-8 h-8 border-4 border-brand-600 border-t-transparent rounded-full animate-spin mr-3"></div>
        Checking your session...
      </div>
    );
  }
  if (auth.status === 'error') {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="max-w-sm p-6 bg-white border border-red-200 rounded-xl shadow-sm text-center" role="alert">
          <h2 className="text-sm font-bold text-slate-900">The server could not be reached</h2>
          <p className="text-xs text-slate-600 mt-1">Check that the application is running, then try again.</p>
          <button onClick={checkSession} className="mt-4 px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-lg text-xs font-semibold">Try again</button>
        </div>
      </div>
    );
  }
  if (auth.status === 'out') {
    return <AuthFlow notice={auth.notice} onLoggedIn={handleLoggedIn} />;
  }
  if (auth.user.must_change_password) {
    return <ChangePasswordPage user={auth.user} onChanged={checkSession} onSignOut={handleLogout} />;
  }
  if (!auth.user.onboarding_completed) {
    return (
      <OnboardingPage user={auth.user} onSignOut={handleLogout}
                      onDone={(user) => setAuth(a => ({ ...a, user: { ...a.user, ...user, onboarding_completed: true } }))} />
    );
  }
  return (
    <App key={auth.user.id} currentUser={auth.user} onLogout={handleLogout}
         initialApprovalId={openApprovalId} />
  );
}

// ============================================================================
// 1. SVG ICONS COMPONENT (Crisp, Self-Contained, Zero External Dependency)
// ============================================================================
function Icon({ name, className = "w-4 h-4", ...props }) {
  const icons = {
    mapPin: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M17.657 16.657L13.414 20.9a2 2 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 11a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
    dashboard: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
      </svg>
    ),
    projects: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" />
      </svg>
    ),
    approvals: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    userCheck: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
      </svg>
    ),
    documents: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
    ),
    deadlines: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
      </svg>
    ),
    reports: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
    ),
    settings: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
    bell: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
      </svg>
    ),
    search: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
      </svg>
    ),
    plus: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
      </svg>
    ),
    check: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
      </svg>
    ),
    filter: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z" />
      </svg>
    ),
    download: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
      </svg>
    ),
    eye: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
      </svg>
    ),
    eyeOff: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
      </svg>
    ),
    checkCircle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    xCircle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    alertTriangle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
      </svg>
    ),
    clock: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    calendar: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
      </svg>
    ),
    chevronRight: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
      </svg>
    ),
    chevronLeft: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
      </svg>
    ),
    logOut: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
      </svg>
    ),
    chevronDown: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
      </svg>
    ),
    refreshCw: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
      </svg>
    ),
    paperclip: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" />
      </svg>
    ),
    shield: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
      </svg>
    ),
    mapPin: (
      <svg viewBox="0 0 24 24" fill="currentColor" className={className} {...props}>
        <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5A2.5 2.5 0 1112 6.5a2.5 2.5 0 010 5z" />
      </svg>
    ),
    arrowRight: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14 5l7 7m0 0l-7 7m7-7H3" />
      </svg>
    ),
    edit: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
      </svg>
    ),
    externalLink: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
      </svg>
    ),
    messageCircle: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 10h.01M12 10h.01M16 10h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
      </svg>
    ),
    sendUp: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 10l7-7m0 0l7 7m-7-7v18" />
      </svg>
    ),
    x: (
      <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" className={className} {...props}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
      </svg>
    ),
  };

  return icons[name] || icons.dashboard;
}

// ============================================================================
// 1b. REFRESH BUTTON (one look, one label, one behaviour on every screen)
// ============================================================================
// Reloads everything the page shows from the server. It never changes any data.
function RefreshButton({ onClick }) {
  const [busy, setBusy] = useState(false);
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);
  const run = async () => {
    if (busy) return;
    setBusy(true);
    try { await onClick(); } finally { if (mounted.current) setBusy(false); }
  };
  return (
    <button
      type="button"
      onClick={run}
      disabled={busy}
      title="Reload the latest data from the server"
      data-testid="refresh-button"
      className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-200 hover:bg-slate-50 disabled:opacity-60 text-slate-700 rounded-lg text-xs font-medium"
    >
      <Icon name="refreshCw" className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
      <span>{busy ? 'Refreshing...' : 'Refresh'}</span>
    </button>
  );
}

// ============================================================================
// 2. STATUS BADGE COMPONENT
// ============================================================================
function StatusBadge({ status, className = "" }) {
  // Fixed-size chips + colour hierarchy (green done, yellow review, red expired, light-green submitted).
  const configs = {
    'Draft': { bg: 'bg-slate-200 text-slate-700 ring-slate-300', dot: 'bg-slate-500', weight: 'font-semibold' },
    'Documents Pending': { bg: 'bg-amber-100 text-amber-950 ring-amber-400', dot: 'bg-amber-600', weight: 'font-semibold' },
    'Ready for Submission': { bg: 'bg-sky-100 text-sky-950 ring-sky-400', dot: 'bg-sky-600', weight: 'font-semibold' },
    'Submitted': { bg: 'bg-emerald-100 text-emerald-900 ring-emerald-300', dot: 'bg-emerald-400', weight: 'font-semibold' },
    'Under Review': { bg: 'bg-yellow-400 text-yellow-950 ring-yellow-500', dot: 'bg-yellow-700', weight: 'font-bold' },
    'Clarification Required': { bg: 'bg-orange-500 text-white ring-orange-600', dot: 'bg-white', weight: 'font-bold' },
    'Approved': { bg: 'bg-emerald-600 text-white ring-emerald-700', dot: 'bg-white', weight: 'font-bold' },
    'Rejected': { bg: 'bg-rose-100 text-rose-900 ring-rose-300', dot: 'bg-rose-600', weight: 'font-bold' },
    'Expired': { bg: 'bg-stone-200 text-stone-800 ring-stone-400', dot: 'bg-stone-600', weight: 'font-bold' }
  };

  const c = configs[status] || { bg: 'bg-slate-100 text-slate-700 ring-slate-200', dot: 'bg-slate-400', weight: 'font-semibold' };

  return (
    <span
      className={`inline-flex items-center justify-center gap-1.5 min-w-[9.75rem] h-7 px-2.5 rounded-md text-[11px] tracking-tight ring-1 ring-inset whitespace-nowrap shadow-sm ${c.bg} ${c.weight} ${className}`}
      title={status}
    >
      <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${c.dot}`} aria-hidden="true"></span>
      <span className="truncate">{status}</span>
    </span>
  );
}

// Priority Badge
// `auto` marks a priority the system raised because a date is close or passed (`reason` says
// which date); `expedited` marks a case a Legal Manager agreed to expedite.
function PriorityBadge({ priority, auto = false, reason = '', expedited = false, manual = false }) {
  const map = {
    'Critical': { chip: 'bg-rose-100 text-rose-900 ring-rose-300', dot: 'bg-rose-600' },
    'High': { chip: 'bg-orange-100 text-orange-950 ring-orange-400', dot: 'bg-orange-600' },
    'Medium': { chip: 'bg-amber-50 text-amber-900 ring-amber-300', dot: 'bg-amber-500' },
    'Low': { chip: 'bg-slate-50 text-slate-500 ring-slate-200', dot: 'bg-slate-400' }
  };
  const c = map[priority] || map.Medium;
  const title = expedited
    ? 'Expedited: this case stays Critical until it is closed.'
    : manual ? 'Set manually by a Legal Manager or the assigned executive.'
      : (auto ? `Set from the dates: ${reason || 'a date is close or has passed'}` : 'Set from the dates: no deadline within 30 days');
  return (
    <span className="inline-flex items-center gap-1" title={title}>
      <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-bold tracking-tight ring-1 ring-inset ${c.chip}`}>
        <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${c.dot}`} aria-hidden="true"></span>
        {priority}
      </span>
      {expedited && (
        <span className="px-1.5 py-0.5 rounded-md text-[9px] font-bold uppercase tracking-wide bg-brand-600 text-white">Expedited</span>
      )}
      {manual && !expedited && (
        <span className="px-1.5 py-0.5 rounded-md text-[9px] font-semibold uppercase tracking-wide bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-200">Manual</span>
      )}
      {auto && !manual && !expedited && (
        <span className="px-1.5 py-0.5 rounded-md text-[9px] font-semibold uppercase tracking-wide bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200">Auto</span>
      )}
    </span>
  );
}

// ============================================================================
// 3. HORIZONTAL TRAIN-STYLE WORKFLOW TRACKER
// ============================================================================
const WORKFLOW_TRACK_COLORS = {
  'Draft': { line: '#94a3b8', node: '#64748b', glow: '#cbd5e1', chip: 'bg-slate-600 text-white', pulse: 'bg-slate-400' },
  'Documents Pending': { line: '#f59e0b', node: '#d97706', glow: '#fcd34d', chip: 'bg-amber-500 text-white', pulse: 'bg-amber-400' },
  'Ready for Submission': { line: '#0ea5e9', node: '#0284c7', glow: '#7dd3fc', chip: 'bg-sky-500 text-white', pulse: 'bg-sky-400' },
  'Submitted': { line: '#34d399', node: '#059669', glow: '#6ee7b7', chip: 'bg-emerald-500 text-white', pulse: 'bg-emerald-400' },
  'Under Review': { line: '#eab308', node: '#ca8a04', glow: '#fde047', chip: 'bg-yellow-400 text-yellow-950', pulse: 'bg-yellow-300' },
  'Clarification Required': { line: '#f97316', node: '#ea580c', glow: '#fdba74', chip: 'bg-orange-500 text-white', pulse: 'bg-orange-400' },
  'Approved': { line: '#16a34a', node: '#15803d', glow: '#86efac', chip: 'bg-emerald-600 text-white', pulse: 'bg-emerald-400' },
  'Rejected': { line: '#9f1239', node: '#881337', glow: '#fecdd3', chip: 'bg-rose-100 text-rose-900', pulse: 'bg-rose-300' },
  'Expired': { line: '#78716c', node: '#57534e', glow: '#d6d3d1', chip: 'bg-stone-200 text-stone-800', pulse: 'bg-stone-400' },
  'Renewal': { line: '#8b5cf6', node: '#7c3aed', glow: '#c4b5fd', chip: 'bg-violet-600 text-white', pulse: 'bg-violet-400' },
  'Renewed': { line: '#14b8a6', node: '#0f766e', glow: '#99f6e4', chip: 'bg-teal-600 text-white', pulse: 'bg-teal-400' },
};

function workflowTrackTone(status) {
  return WORKFLOW_TRACK_COLORS[status] || WORKFLOW_TRACK_COLORS['Draft'];
}

/** Hero gradient for the approval drawer header — colour signals current status. */
function statusHeroGradient(status) {
  const map = {
    'Draft': 'from-slate-700 via-slate-600 to-slate-800',
    'Documents Pending': 'from-amber-600 via-orange-500 to-amber-700',
    'Ready for Submission': 'from-sky-700 via-sky-600 to-blue-800',
    'Submitted': 'from-emerald-600 via-teal-600 to-emerald-800',
    'Under Review': 'from-yellow-500 via-amber-500 to-yellow-600',
    'Clarification Required': 'from-orange-600 via-orange-500 to-amber-700',
    'Approved': 'from-emerald-700 via-emerald-600 to-teal-800',
    'Rejected': 'from-stone-700 via-stone-600 to-rose-900',
    'Expired': 'from-stone-600 via-stone-500 to-stone-700',
  };
  return map[status] || 'from-slate-800 via-slate-700 to-slate-900';
}

function DrawerMetricChip({ icon, value, label, tone = 'slate' }) {
  const tones = {
    slate: { wrap: 'bg-slate-50 border-slate-200', value: 'text-slate-900', label: 'text-slate-500', icon: 'text-slate-500' },
    amber: { wrap: 'bg-amber-50 border-amber-200', value: 'text-amber-700', label: 'text-amber-800/70', icon: 'text-amber-600' },
    orange: { wrap: 'bg-orange-50 border-orange-200', value: 'text-orange-700', label: 'text-orange-800/70', icon: 'text-orange-600' },
    rose: { wrap: 'bg-rose-50 border-rose-200', value: 'text-rose-700', label: 'text-rose-800/70', icon: 'text-rose-600' },
    emerald: { wrap: 'bg-emerald-50 border-emerald-200', value: 'text-emerald-700', label: 'text-emerald-800/70', icon: 'text-emerald-600' },
    sky: { wrap: 'bg-sky-50 border-sky-200', value: 'text-sky-700', label: 'text-sky-800/70', icon: 'text-sky-600' },
  };
  const t = tones[tone] || tones.slate;
  return (
    <div className={`rounded-xl border px-3 py-2.5 min-w-0 ${t.wrap}`}>
      <div className="flex items-center gap-1.5 mb-1">
        {icon ? <Icon name={icon} className={`w-3.5 h-3.5 ${t.icon}`} /> : null}
        <div className={`text-[10px] font-bold uppercase tracking-wide ${t.label}`}>{label}</div>
      </div>
      <div className={`text-lg font-bold leading-tight truncate ${t.value}`}>{value}</div>
    </div>
  );
}

function DrawerInfoTile({ label, children, accent = 'slate' }) {
  const bar = {
    slate: 'bg-slate-300',
    sky: 'bg-sky-500',
    emerald: 'bg-emerald-500',
    amber: 'bg-amber-500',
    orange: 'bg-orange-500',
    rose: 'bg-rose-500',
    brand: 'bg-brand-600',
  }[accent] || 'bg-slate-300';
  return (
    <div className="relative pl-3 min-w-0">
      <span className={`absolute left-0 top-0.5 bottom-0.5 w-1 rounded-full ${bar}`} aria-hidden="true" />
      <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-0.5 text-[13px] font-bold text-slate-950 leading-snug break-words">{children}</div>
    </div>
  );
}

// Stops appear only once they can be reached: Ready → Submitted → Under Review → Sanctioned,
// then a faded Renewal once sanctioned, then a faded Renewed once a renewal is under way.
// Clarification Required and Expired appear only when they actually happen.
function buildWorkflowStages(currentStatus, renewals, validityExpiry) {
  const list = renewals || [];
  const openRenewal = list.find(r => OPEN_RENEWAL_STATUSES.includes(r.status));
  const certificate = currentStatus === 'Approved' || currentStatus === 'Expired';
  const renewing = !!openRenewal && certificate;
  const renewedCount = list.filter(r => r.status === 'Approved').length;
  const justRenewed = currentStatus === 'Approved' && !renewing && renewedCount > 0;
  const validNote = validityExpiry ? `Valid until ${formatDay(validityExpiry)}` : '';

  const stages = [];
  const add = (key, label, extra = {}) => stages.push({ key, label, ...extra });
  const prep = ['Draft', 'Documents Pending'].includes(currentStatus) ? currentStatus : 'Ready for Submission';
  add('Ready for Submission', prep);
  add('Submitted', 'Submitted');
  add('Under Review', 'Under Review');
  if (currentStatus === 'Clarification Required') add('Clarification Required', 'Clarification Required');
  if (currentStatus === 'Rejected') {
    add('Rejected', 'Rejected');
  } else {
    add('Approved', 'Sanctioned', {
      note: renewedCount > 0 && !justRenewed ? `Renewed ×${renewedCount}` : '',
      hereNote: validNote,
    });
  }
  if (certificate) {
    if (justRenewed) {
      add('Renewal', 'Renewal');
      add('Renewed', 'Renewed', { hereNote: validNote });
      add('Renewal', 'Next renewal');
    } else {
      if (currentStatus === 'Expired') add('Expired', 'Expired', { hereNote: validityExpiry ? `On ${formatDay(validityExpiry)}` : '' });
      add('Renewal', 'Renewal', { hereNote: renewing ? openRenewal.status : '' });
      if (renewing) add('Renewed', 'Renewed');
    }
  }

  const statusKey = {
    'Draft': 'Ready for Submission', 'Documents Pending': 'Ready for Submission',
    'Ready for Submission': 'Ready for Submission',
  }[currentStatus] || currentStatus;
  let currentIndex;
  if (renewing) currentIndex = stages.findIndex(s => s.key === 'Renewal');
  else if (justRenewed) currentIndex = stages.findIndex(s => s.key === 'Renewed');
  else currentIndex = stages.findIndex(s => s.key === statusKey);
  if (currentIndex < 0) currentIndex = 0;

  const toneKey = renewing ? 'Renewal' : justRenewed ? 'Renewed' : currentStatus;
  const nowLabel = renewing ? `Renewal (${openRenewal.status})`
    : justRenewed ? 'Renewed'
      : currentStatus === 'Approved' ? 'Sanctioned' : currentStatus;
  return { stages, currentIndex, openRenewal, renewing, toneKey, nowLabel };
}

function ChevronPipelineTracker({ currentStatus, approvalType, projectName, assigneeName, renewals = [], validityExpiry }) {
  const { stages, currentIndex, openRenewal, renewing, toneKey, nowLabel } =
    buildWorkflowStages(currentStatus, renewals, validityExpiry);
  const activeTone = workflowTrackTone(toneKey);
  const titleLine = [approvalType, projectName].filter(Boolean).join(' — ');
  const execLine = assigneeName || '';

  return (
    <div className="w-full" data-testid="workflow-train-tracker">
      {/* Live “arrived at” chip — like train apps */}
      <div className="flex justify-center mb-3">
        <div className={`inline-flex max-w-full items-start gap-2 rounded-xl px-3 py-2 shadow-md ${activeTone.chip}`}>
          <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white/20">
            <Icon name="mapPin" className="w-3.5 h-3.5" />
          </span>
          <div className="min-w-0">
            <div className="text-[11px] font-bold leading-tight">
              Now at {nowLabel}
            </div>
            {titleLine ? (
              <div className="text-[12px] font-semibold leading-snug mt-0.5 truncate opacity-95">
                {titleLine}
              </div>
            ) : null}
            {execLine ? (
              <div className="text-[10px] font-medium opacity-80 truncate mt-0.5">{execLine}</div>
            ) : null}
          </div>
        </div>
      </div>

      <div className="overflow-x-auto px-1 pb-1">
        <div className="train-track relative min-w-[600px] px-4 pt-2 pb-8">
          {/* Base track */}
          <div className="train-track-line absolute left-8 right-8 top-[22px] h-[6px] rounded-full bg-slate-200" />
          {/* Progress fill */}
          <div
            className="train-track-progress absolute left-8 top-[22px] h-[6px] rounded-full transition-all duration-500"
            style={{
              width: `calc((100% - 4rem) * ${currentIndex / Math.max(stages.length - 1, 1)})`,
              background: `linear-gradient(90deg, ${workflowTrackTone(stages[Math.max(0, currentIndex - 1)].key).line}, ${activeTone.line})`,
              boxShadow: `0 0 12px ${activeTone.glow}`,
            }}
          />

          <div className="relative flex justify-between items-start">
            {stages.map((stage, idx) => {
              const done = idx < currentIndex;
              const here = idx === currentIndex;
              const ahead = idx > currentIndex;
              const tone = here
                ? activeTone
                : done
                  ? workflowTrackTone(stage.key)
                  : { line: '#cbd5e1', node: '#94a3b8', glow: '#e2e8f0' };

              return (
                <div
                  key={`${stage.key}-${idx}`}
                  className={`flex flex-col items-center flex-1 min-w-0 relative ${ahead ? 'opacity-50' : ''}`}
                  data-testid={`workflow-stage-${idx}`}
                >
                  <div className="relative z-[1] flex items-center justify-center h-11">
                    {here ? (
                      <div className="relative">
                        <span
                          className={`absolute inset-0 rounded-full animate-ping opacity-40 ${activeTone.pulse}`}
                          aria-hidden="true"
                        />
                        <div
                          className="relative flex h-10 w-10 items-center justify-center rounded-full text-white shadow-lg ring-4 ring-white"
                          style={{ backgroundColor: activeTone.node, boxShadow: `0 0 0 4px ${activeTone.glow}` }}
                          title={currentStatus}
                        >
                          <Icon name="mapPin" className="w-5 h-5" />
                        </div>
                      </div>
                    ) : (
                      <div
                        className="h-4 w-4 rounded-full border-2 border-white shadow"
                        style={{
                          backgroundColor: done ? tone.node : '#fff',
                          outline: `2px ${done ? 'solid' : 'dashed'} ${tone.node}`,
                        }}
                        title={stage.label}
                      />
                    )}
                  </div>
                  <div className={`mt-2 text-center px-1 ${here ? 'font-bold' : done ? 'font-semibold' : 'font-medium'}`}>
                    <div
                      className={`text-[11px] leading-tight break-words ${
                        here ? 'text-slate-900' : done ? 'text-slate-700' : 'text-slate-400'
                      }`}
                    >
                      {stage.label}
                    </div>
                    {here && (
                      <div
                        className="mt-1 inline-flex items-center rounded-full px-2 py-0.5 text-[9px] font-bold uppercase tracking-wide text-white"
                        style={{ backgroundColor: activeTone.node }}
                      >
                        Current
                      </div>
                    )}
                    {here && stage.hereNote && (
                      <div className="mt-1 text-[10px] font-semibold text-slate-500">{stage.hereNote}</div>
                    )}
                    {done && (
                      <div className="mt-1 text-[9px] font-semibold uppercase tracking-wide text-slate-400">
                        {stage.note || 'Done'}
                      </div>
                    )}
                    {ahead && (
                      <div className="mt-1 text-[9px] font-semibold uppercase tracking-wide text-slate-400">
                        {idx === currentIndex + 1 ? 'Next' : 'Later'}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {currentStatus === 'Clarification Required' && (
        <div className="mt-1 text-xs font-semibold text-orange-900 flex items-center gap-1.5 bg-orange-50 p-2.5 rounded-xl border border-orange-200">
          <Icon name="alertTriangle" className="w-4 h-4 shrink-0 text-orange-600" />
          <span>Authority asked for clarification — reply, then return to Under Review.</span>
        </div>
      )}
      {currentStatus === 'Rejected' && (
        <div className="mt-1 text-xs font-semibold text-rose-800 flex items-center gap-1.5 bg-rose-50 p-2.5 rounded-xl border border-rose-200">
          <Icon name="xCircle" className="w-4 h-4 shrink-0" />
          <span>The authority rejected this application. A shortfall reply or a new submission is required.</span>
        </div>
      )}
      {currentStatus === 'Expired' && !renewing && (
        <div className="mt-1 text-xs font-semibold text-red-900 flex items-center gap-1.5 bg-red-50 p-2.5 rounded-xl border border-red-200">
          <Icon name="clock" className="w-4 h-4 shrink-0 text-red-600" />
          <span>Sanctioned earlier, but statutory validity has lapsed. File a renewal immediately.</span>
        </div>
      )}
      {renewing && (
        <div className="mt-1 text-xs font-semibold text-violet-900 flex items-center gap-1.5 bg-violet-50 p-2.5 rounded-xl border border-violet-200">
          <Icon name="refreshCw" className="w-4 h-4 shrink-0 text-violet-600" />
          <span>
            Renewal {openRenewal.renewal_code ? `${openRenewal.renewal_code} ` : ''}is {openRenewal.status.toLowerCase()}
            {currentStatus === 'Expired' ? ' — the earlier approval has lapsed.' : ' — the current approval is still valid.'}
          </span>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 3b. DATA SYNCHRONISATION HELPERS
// ============================================================================
// Parses a JSON body, returning null when the body is empty or not JSON (e.g. an HTML 500 page).
async function readJson(res) {
  try {
    return await res.json();
  } catch (e) {
    return null;
  }
}

// GET helper that rejects on any non-2xx response or non-JSON body instead of
// silently handing an error page to React state.
async function apiGet(url) {
  const res = await fetch(url);
  const body = await readJson(res);
  if (!res.ok) {
    const err = new Error((body && body.error) || `Request to ${url} failed (HTTP ${res.status})`);
    err.status = res.status;
    throw err;
  }
  if (body === null) throw new Error(`Invalid response from ${url}`);
  return body;
}

// Human readable message for a failed (non-2xx) mutation response.
async function errorMessage(res, fallback) {
  const body = await readJson(res);
  return (body && body.error) || `${fallback} (HTTP ${res.status})`;
}

// Starts a document download. The server is asked first, so a missing file (or an expired
// session) produces a message in the app instead of navigating to a raw error page. The file
// itself is sent as an attachment, so the browser saves it and stays on the current page.
async function downloadDocument(docId, notify) {
  const url = `/api/documents/${docId}/download`;
  const controller = new AbortController();
  try {
    const res = await fetch(url, { signal: controller.signal });
    if (!res.ok) {
      notify(await errorMessage(res, 'The document could not be downloaded'), 'error');
      return;
    }
    controller.abort(); // headers are enough; the browser fetches the file itself below
  } catch (err) {
    if (err.name !== 'AbortError') {
      notify('The document could not be downloaded. Check your connection and try again.', 'error');
      return;
    }
  }
  const link = document.createElement('a');
  link.href = url;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  link.remove();
}

// Optional form fields must reach the API as null, not '': an empty-string date is stored
// as '' and later breaks date parsing on the server (e.g. /api/stats).
function blankToNull(value) {
  return typeof value === 'string' && value.trim() === '' ? null : value;
}

// Loading flag plus a ref that updates synchronously, so a second submit that arrives before
// React re-renders (double click, Enter key repeat) is ignored.
function useLoadingFlag() {
  const [loading, setLoadingState] = useState(false);
  const loadingRef = useRef(false);
  const setLoading = (value) => {
    loadingRef.current = value;
    setLoadingState(value);
  };
  return [loading, setLoading, loadingRef];
}

// Shared resources held in App state, and the endpoint each one is loaded from.
const RESOURCE_URLS = {
  stats: '/api/stats',
  projects: '/api/projects',
  approvals: '/api/approvals',
  authorities: '/api/authorities',
  documents: '/api/documents',
  deadlines: '/api/deadlines',
  notifications: '/api/notifications',
  users: '/api/users'
};

const RESOURCE_LABELS = {
  stats: 'dashboard statistics',
  projects: 'projects',
  approvals: 'approvals',
  authorities: 'authorities',
  documents: 'documents',
  deadlines: 'deadlines',
  notifications: 'notifications',
  users: 'users'
};

// What each kind of change affects. `resources` are refetched into App state; `views` makes
// views that keep their own copy of the data (project profile, reports, approval drawer)
// refetch it too. Derived from what the server writes for each action:
//  - approval create/status/assign: approval rows, project counts, KPIs, deadlines, notifications
//  - document upload/verify: documents and the activity feed in /api/stats
//  - verified deadline: the approval's official deadline, deadline queues, activity feed
//  - internal review: the approval row and activity feed
//  - project create: project list and KPIs
const SYNC_PLANS = {
  approval: { resources: ['approvals', 'stats', 'projects', 'deadlines', 'notifications'], views: true },
  assignment: { resources: ['approvals', 'stats', 'deadlines', 'notifications'], views: true },
  review: { resources: ['approvals', 'stats'], views: true },
  document: { resources: ['documents', 'stats'], views: true },
  deadline: { resources: ['approvals', 'stats', 'deadlines'], views: true },
  //  - priority, expedite request/decision, renewal: the approval row (priority, dates, status), deadline
  //    queues, notifications, and renewal documents
  workflow: { resources: ['approvals', 'stats', 'deadlines', 'notifications', 'documents'], views: true },
  // A project's name appears on its approvals, documents and deadlines too.
  project: { resources: ['projects', 'stats', 'approvals', 'documents', 'deadlines'], views: true },
  notifications: { resources: ['notifications'], views: false }
};

// ============================================================================
// 4. MAIN APPLICATION ROOT COMPONENT
// ============================================================================
const SIDEBAR_COLLAPSED_KEY = 'cscd.sidebarCollapsed';

function App({ currentUser, onLogout, initialApprovalId = null }) {
  // Navigation & View state — restored from URL hash / session so refresh keeps the page.
  const initialNav = useMemo(() => initialNavFromLocation(currentUser), [currentUser?.id]);
  const [activeTab, setActiveTab] = useState(initialNav.tab);
  // Keep managers off My Assigned and executives off All Approvals if a prior tab stuck.
  useEffect(() => {
    if (activeTab === 'all-approvals' && !canViewAllApprovals(currentUser)) setActiveTab('overview');
    if (activeTab === 'my-approvals' && !canViewMyAssigned(currentUser)) setActiveTab('overview');
  }, [activeTab, currentUser]);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try { return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === '1'; } catch (_) { return false; }
  });
  // Temporary expand while the pointer is over a collapsed rail (does not change the saved preference).
  const [sidebarPeek, setSidebarPeek] = useState(false);
  const sidebarLeaveTimer = useRef(null);
  const sidebarCompact = sidebarCollapsed && !sidebarPeek;
  const clearSidebarLeaveTimer = () => {
    if (sidebarLeaveTimer.current) {
      clearTimeout(sidebarLeaveTimer.current);
      sidebarLeaveTimer.current = null;
    }
  };
  const onSidebarEnter = () => {
    clearSidebarLeaveTimer();
    if (sidebarCollapsed) setSidebarPeek(true);
  };
  const onSidebarLeave = () => {
    clearSidebarLeaveTimer();
    if (!sidebarCollapsed) return;
    sidebarLeaveTimer.current = setTimeout(() => setSidebarPeek(false), 120);
  };
  useEffect(() => () => clearSidebarLeaveTimer(), []);
  const toggleSidebar = () => {
    clearSidebarLeaveTimer();
    setSidebarPeek(false);
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try { localStorage.setItem(SIDEBAR_COLLAPSED_KEY, next ? '1' : '0'); } catch (_) { /* ignore */ }
      return next;
    });
  };
  const [globalSearch, setGlobalSearch] = useState('');
  const [selectedProjectId, setSelectedProjectId] = useState(initialNav.projectId);
  const [selectedApprovalId, setSelectedApprovalId] = useState(
    () => (initialApprovalId ? Number(initialApprovalId) : null)
  );
  // When an approval was opened from the chatbot, closing the drawer returns to chat.
  const openedApprovalFromChatRef = useRef(false);
  const [chatResumeKey, setChatResumeKey] = useState(0);
  // Open the approval from an email deep link once the workspace is ready.
  useEffect(() => {
    if (!initialApprovalId) return;
    setSelectedApprovalId(Number(initialApprovalId));
  }, [initialApprovalId]);

  // Keep the address bar in sync so browser refresh / back stays on this page.
  useEffect(() => {
    const current = parseAppRoute();
    // Keep an approval deep-link in the URL only while that drawer is open.
    if (
      current?.kind === 'approval'
      && selectedApprovalId
      && current.approvalId === Number(selectedApprovalId)
    ) {
      writeStoredNav(activeTab, selectedProjectId);
      return;
    }
    const next = routeHashFor(activeTab, selectedProjectId);
    if (window.location.hash !== next) {
      try {
        history.replaceState(null, '', `${window.location.pathname}${window.location.search}${next}`);
      } catch (_) {
        window.location.hash = next;
      }
    }
    writeStoredNav(activeTab, selectedProjectId);
  }, [activeTab, selectedProjectId, selectedApprovalId]);

  useEffect(() => {
    const onHash = () => {
      const route = parseAppRoute();
      if (!route) return;
      if (route.kind === 'approval') {
        setSelectedApprovalId(route.approvalId);
        return;
      }
      if (route.kind === 'project') {
        setSelectedProjectId(route.projectId);
        setActiveTab('project-profile');
        return;
      }
      if (route.kind === 'tab') {
        if (route.tab === 'all-approvals' && !canViewAllApprovals(currentUser)) return;
        if (route.tab === 'my-approvals' && !canViewMyAssigned(currentUser)) return;
        setActiveTab(route.tab);
        if (route.tab === 'projects') setSelectedProjectId(null);
      }
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [currentUser]);
  // Filters applied when opening Approvals from an overview pie-chart slice.
  const [approvalsNavFilter, setApprovalsNavFilter] = useState(null);
  // There is no city switcher: everyone works in the location saved on their account (chosen at
  // sign-up), and the server scopes every request to it.
  useState(() => {
    try { localStorage.removeItem(CITY_FILTER_STORAGE_KEY); } catch (_) { /* ignore */ }
    setActiveCityScope('ALL');
    return null;
  });
  
  // Data state
  const [stats, setStats] = useState(null);
  // Dashboard metrics load state: the error from the latest failed load (null when fine),
  // and whether a load is currently in flight.
  const [statsError, setStatsError] = useState(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [projects, setProjects] = useState([]);
  const [approvals, setApprovals] = useState([]);
  const [authorities, setAuthorities] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [deadlines, setDeadlines] = useState(null);
  const [reportsData, setReportsData] = useState(null);
  const [users, setUsers] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [lastCheck, setLastCheck] = useState(null);      // last daily reminder check (Legal Manager only)
  const [runningCheck, setRunningCheck] = useState(false);

  // The signed-in user arrives from the server session (props); there is no client-side role switching.
  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const [notifFilter, setNotifFilter] = useState('all');          // bell: all | unread
  const [isChangePasswordOpen, setIsChangePasswordOpen] = useState(false);

  // Modals state
  const [isNewProjectModalOpen, setIsNewProjectModalOpen] = useState(false);
  const [editingProject, setEditingProject] = useState(null);       // the project open in the Edit Project form
  const [isNewApprovalModalOpen, setIsNewApprovalModalOpen] = useState(false);
  const [isStatusModalOpen, setIsStatusModalOpen] = useState(false);
  const [isAssignModalOpen, setIsAssignModalOpen] = useState(false);
  const [isUploadDocModalOpen, setIsUploadDocModalOpen] = useState(false);
  const [isVerifiedDeadlineModalOpen, setIsVerifiedDeadlineModalOpen] = useState(false);
  const [previewDocId, setPreviewDocId] = useState(null);
  const [activeApprovalForModal, setActiveApprovalForModal] = useState(null);
  const [expediteApproval, setExpediteApproval] = useState(null);      // Deadlines page: Expedite Case
  const [renewalApproval, setRenewalApproval] = useState(null);        // Deadlines page: File / manage renewal
  const [recordDateApprovalId, setRecordDateApprovalId] = useState(null); // preselects the approval in the verified-date form

  // Toast state
  const [toast, setToast] = useState(null);

  const toastTimer = useRef(null);
  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    // Restart the timer so an older toast cannot dismiss a newer one early.
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 4000);
  };

  // Incremented after every change so views that keep their own copy of server data
  // (project profile, reports, approval drawer) refetch it.
  const [syncVersion, setSyncVersion] = useState(0);

  // Latest request number per resource: a slow, older response must not overwrite a newer one.
  const requestSeq = useRef({});

  const applyResource = (key, data) => {
    switch (key) {
      case 'stats': setStats(data); break;
      case 'projects': setProjects(data); break;
      case 'approvals': setApprovals(data); break;
      case 'authorities': {
        const order = Object.keys(AUTHORITY_LOGO_FILES);
        const rank = (code) => {
          const i = order.indexOf(code);
          return i === -1 ? 999 : i;
        };
        const rows = Array.isArray(data) ? [...data] : [];
        rows.sort((a, b) => rank(a.code) - rank(b.code) || String(a.short_name || '').localeCompare(String(b.short_name || '')));
        setAuthorities(rows);
        break;
      }
      case 'documents': setDocuments(data); break;
      case 'deadlines': setDeadlines(data); break;
      case 'users': setUsers(data); break;
      case 'notifications':
        setNotifications(data.notifications || []);
        setUnreadCount(data.unread_count || 0);
        setLastCheck(data.last_check || null);
        break;
      default: break;
    }
  };

  // Refetch only the named resources. Each one succeeds or fails independently, so one
  // failing endpoint no longer blocks the others from updating.
  const refreshResources = async (keys) => {
    const seqs = {};
    keys.forEach(key => {
      requestSeq.current[key] = (requestSeq.current[key] || 0) + 1;
      seqs[key] = requestSeq.current[key];
    });
    if (keys.includes('stats')) setStatsLoading(true);
    const results = await Promise.allSettled(keys.map(key => apiGet(RESOURCE_URLS[key])));
    const failed = [];
    results.forEach((result, i) => {
      const key = keys[i];
      const isLatest = requestSeq.current[key] === seqs[key];
      if (result.status === 'fulfilled') {
        if (isLatest) {
          applyResource(key, result.value);
          if (key === 'stats') { setStatsError(null); setStatsLoading(false); }
        }
      } else {
        console.error(`Error refreshing ${key}:`, result.reason);
        failed.push(RESOURCE_LABELS[key]);
        if (key === 'stats' && isLatest) {
          // A network failure surfaces as a bare TypeError ("Failed to fetch"); say what it means.
          setStatsError(result.reason instanceof TypeError
            ? 'Could not reach the server.'
            : (result.reason && result.reason.message) || 'Unknown error.');
          setStatsLoading(false);
        }
      }
    });
    if (failed.length > 0) {
      showToast(`Could not refresh ${failed.join(', ')}. Displayed data may be out of date.`, 'error');
    }
    return failed.length === 0;
  };

  // Called after a successful change: refetches just the data that change affects.
  const syncAfter = (kind) => {
    const plan = SYNC_PLANS[kind];
    if (plan.views) setSyncVersion(v => v + 1);
    return refreshResources(plan.resources);
  };

  // Full refresh: initial load and every "Refresh" button.
  const fetchData = () => {
    setSyncVersion(v => v + 1);
    return refreshResources(Object.keys(RESOURCE_URLS));
  };

  useEffect(() => {
    fetchData();
  }, []);

  // The server scopes every list, the overview and the deadlines to the user's own location.
  const viewProjects = projects;
  const viewApprovals = approvals;
  const viewDocuments = documents;
  const viewStats = stats;

  // Quick Switch Project Detail
  const openProjectProfile = (projectId) => {
    setSelectedProjectId(projectId);
    setActiveTab('project-profile');
  };

  // Quick Open Approval Detail
  const openApprovalDetail = (approvalId) => {
    openedApprovalFromChatRef.current = false;
    setSelectedApprovalId(approvalId);
  };

  // ---- Notification bell actions -------------------------------------------
  const markNotificationRead = async (n) => {
    if (n.is_read) return true;
    try {
      const res = await fetch(`/api/notifications/${n.id}/read`, { method: 'PATCH' });
      if (!res.ok) throw new Error(await errorMessage(res, 'Failed to mark the notification as read'));
      // Reflect it at once; the refetch below makes the server the source of truth.
      setNotifications(list => list.map(x => (x.id === n.id ? { ...x, is_read: 1 } : x)));
      setUnreadCount(c => Math.max(0, c - 1));
      syncAfter('notifications');
      return true;
    } catch (err) {
      console.error(err);
      showToast(err.message || 'Failed to mark the notification as read', 'error');
      return false;
    }
  };

  // Opening a notification marks it read and goes to what it is about.
  const openNotification = async (n) => {
    setIsNotifOpen(false);
    await markNotificationRead(n);
    if (n.approval_id) {
      openApprovalDetail(n.approval_id);
    } else if (n.project_id) {
      openProjectProfile(n.project_id);
    } else {
      setActiveTab('deadlines');   // the daily summary points at the deadlines overview
    }
  };

  const markAllNotificationsRead = async () => {
    try {
      const res = await fetch('/api/notifications/mark-all-read', { method: 'POST' });
      if (!res.ok) throw new Error(await errorMessage(res, 'Failed to mark notifications as read'));
      syncAfter('notifications');
    } catch (err) {
      console.error(err);
      showToast(err.message || 'Failed to mark notifications as read', 'error');
    }
  };

  const markNotificationUnread = async (n) => {
    try {
      await apiSend(`/api/notifications/${n.id}/unread`, 'PATCH');
      setNotifications(list => list.map(x => (x.id === n.id ? { ...x, is_read: 0 } : x)));
      setUnreadCount(c => c + (n.is_read ? 1 : 0));
      syncAfter('notifications');
    } catch (err) {
      console.error(err);
      showToast(err.message || 'Failed to mark the notification as unread', 'error');
    }
  };

  // Removes it from this person's inbox only; the stored notification and other inboxes are untouched.
  const dismissNotification = async (n) => {
    try {
      await apiSend(`/api/notifications/${n.id}`, 'DELETE');
      setNotifications(list => list.filter(x => x.id !== n.id));
      setUnreadCount(c => Math.max(0, c - (n.is_read ? 0 : 1)));
      syncAfter('notifications');
    } catch (err) {
      console.error(err);
      showToast(err.message || 'Failed to remove the notification', 'error');
    }
  };

  // Legal Manager: run today's reminder check now instead of waiting for the daily run.
  const runReminderCheck = async () => {
    if (runningCheck) return;
    setRunningCheck(true);
    try {
      const res = await fetch('/api/notifications/run-check', { method: 'POST' });
      if (!res.ok) throw new Error(await errorMessage(res, 'The reminder check failed'));
      const body = await res.json();
      showToast(`Reminder check for ${formatDay(body.run_date)}: ${body.created} new, ${body.duplicates} already sent.`);
      syncAfter('notifications');
    } catch (err) {
      console.error(err);
      showToast(err.message || 'The reminder check failed', 'error');
    } finally {
      setRunningCheck(false);
    }
  };

  const bellNotifications = notifFilter === 'unread' ? notifications.filter(n => !n.is_read) : notifications;

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 text-slate-800">
      
      {/* Toast Notification Container */}
      {toast && (
        <div className={`fixed top-4 right-4 z-50 flex items-center gap-2 px-4 py-3 rounded-lg shadow-lg text-sm font-medium transition-all duration-300 animate-slide-in text-white border ${
          toast.type === 'error' ? 'bg-rose-700 border-rose-600' : 'bg-slate-800 border-slate-700'
        }`}>
          <Icon name={toast.type === 'error' ? 'alertTriangle' : 'checkCircle'} className={`w-5 h-5 ${toast.type === 'error' ? 'text-rose-200' : 'text-emerald-400'}`} />
          <span>{toast.message}</span>
        </div>
      )}

      {isChangePasswordOpen && (
        <ModalShell title="Change password" subtitle={currentUser.name} onClose={() => setIsChangePasswordOpen(false)}>
          <ChangePasswordForm
            onCancel={() => setIsChangePasswordOpen(false)}
            onDone={() => { setIsChangePasswordOpen(false); showToast('Password changed. Your other devices were signed out.'); }}
          />
        </ModalShell>
      )}

      {/* ======================================================================
          SIDEBAR NAVIGATION
          Collapsed rail peeks open on hover (labels), then returns when the pointer leaves.
      ====================================================================== */}
      {sidebarCollapsed && (
        <div className="w-[4.5rem] flex-shrink-0" aria-hidden="true" data-testid="sidebar-spacer" />
      )}
      <aside
        className={`bg-[#1c1f24] text-slate-300 flex flex-col flex-shrink-0 z-40 transition-[width,box-shadow] duration-200 ease-out ${
          sidebarCompact ? 'w-[4.5rem]' : 'w-[16.5rem]'
        } ${
          sidebarCollapsed
            ? `absolute inset-y-0 left-0 ${sidebarPeek ? 'shadow-2xl shadow-black/40' : ''}`
            : 'relative'
        }`}
        data-testid="app-sidebar"
        data-collapsed={sidebarCompact ? 'true' : 'false'}
        data-peek={sidebarPeek ? 'true' : 'false'}
        onMouseEnter={onSidebarEnter}
        onMouseLeave={onSidebarLeave}
      >
        <div className={`flex items-center border-b border-white/10 ${
          sidebarCompact ? 'h-[4.25rem] px-2 justify-center' : 'h-[4.5rem] px-4 gap-2'
        }`}>
          <BrandLogo onDark size={sidebarCompact ? 'mark' : 'sidebar'} />
          {!sidebarCompact && (
            <button
              type="button"
              onClick={toggleSidebar}
              className="ml-auto flex items-center justify-center w-8 h-8 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
              title={sidebarCollapsed ? 'Keep navigation open' : 'Close navigation'}
              aria-label={sidebarCollapsed ? 'Keep navigation open' : 'Close navigation'}
              aria-expanded="true"
              data-testid="sidebar-toggle"
            >
              <Icon name={sidebarCollapsed ? 'chevronRight' : 'chevronLeft'} className="w-4 h-4" />
            </button>
          )}
          {sidebarCompact && (
            <button
              type="button"
              onClick={toggleSidebar}
              className="absolute top-3.5 right-1.5 flex items-center justify-center w-7 h-7 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
              title="Open navigation"
              aria-label="Open navigation"
              aria-expanded="false"
              data-testid="sidebar-toggle"
            >
              <Icon name="chevronRight" className="w-4 h-4" />
            </button>
          )}
        </div>

        <nav className={`flex-1 py-3 overflow-y-auto overflow-x-hidden ${sidebarCompact ? 'px-2' : 'px-3'}`}>
          {[
            {
              id: 'workspace',
              label: 'Workspace',
              items: [
                { id: 'overview', label: 'Overview', icon: 'dashboard' },
              ],
            },
            {
              id: 'clearance',
              label: 'Clearance',
              items: [
                { id: 'projects', label: 'Projects', icon: 'projects' },
                { id: 'all-approvals', label: 'All Approvals', icon: 'approvals' },
                { id: 'my-approvals', label: 'My Assigned', icon: 'userCheck' },
                { id: 'documents', label: 'Documents', icon: 'documents' },
                { id: 'deadlines', label: 'Deadlines', icon: 'deadlines' },
              ],
            },
            {
              id: 'operations',
              label: 'Operations',
              items: [
                { id: 'reports', label: 'Reports', icon: 'reports' },
                { id: 'notifications', label: 'Notifications', icon: 'bell', badge: unreadCount > 0 ? unreadCount : null },
                { id: 'audit', label: 'Audit History', icon: 'shield' },
                { id: 'users-settings', label: 'Users & Settings', icon: 'settings' },
              ],
            },
          ].map(group => {
            const visible = group.items.filter(item =>
              (item.id !== 'reports' || canViewReports(currentUser))
              && (item.id !== 'audit' || canViewAudit(currentUser))
              && (item.id !== 'users-settings' || canManageUsers(currentUser))
              && (item.id !== 'all-approvals' || canViewAllApprovals(currentUser))
              && (item.id !== 'my-approvals' || canViewMyAssigned(currentUser))
            );
            if (!visible.length) return null;
            return (
              <div key={group.id} className={sidebarCompact ? 'mb-2' : 'mb-4'}>
                {!sidebarCompact && (
                  <div className="text-[10px] font-bold text-slate-500 tracking-[0.14em] uppercase px-3 mb-1.5">
                    {group.label}
                  </div>
                )}
                <div className="space-y-0.5">
                  {visible.map(item => {
                    const isActive = activeTab === item.id || (activeTab === 'project-profile' && item.id === 'projects');
                    const showUnreadBadge = item.id === 'notifications' && item.badge != null && item.badge !== 0;
                    return (
                      <button
                        key={item.id}
                        title={item.label}
                        aria-label={item.label}
                        onClick={() => {
                          setActiveTab(item.id);
                          if (item.id === 'projects') setSelectedProjectId(null);
                          if (item.id === 'all-approvals') setApprovalsNavFilter(null);
                        }}
                        className={`relative w-full flex items-center rounded-lg text-[13px] font-medium transition-colors ${
                          sidebarCompact ? 'justify-center px-2 py-2.5' : 'justify-between gap-2 px-3 py-2'
                        } ${
                          isActive
                            ? 'bg-white/10 text-white'
                            : 'text-slate-400 hover:bg-white/5 hover:text-slate-100'
                        }`}
                      >
                        {isActive && (
                          <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-brand-600" />
                        )}
                        <div className={`flex items-center min-w-0 ${sidebarCompact ? '' : 'gap-3'}`}>
                          <Icon name={item.icon} className={`w-[18px] h-[18px] flex-shrink-0 ${isActive ? 'text-white' : 'text-slate-400'}`} />
                          {!sidebarCompact && (
                            <span className="truncate">{item.label}</span>
                          )}
                        </div>
                        {!sidebarCompact && showUnreadBadge && (
                          <span className="min-w-[1.25rem] h-5 px-1.5 rounded-full bg-blue-600 text-white text-[11px] font-bold flex items-center justify-center flex-shrink-0">
                            {item.badge > 99 ? '99+' : item.badge}
                          </span>
                        )}
                        {sidebarCompact && showUnreadBadge && (
                          <span className="absolute top-1 right-1 min-w-[0.9rem] h-3.5 px-1 rounded-full bg-blue-600 text-white text-[9px] font-bold flex items-center justify-center leading-none">
                            {item.badge > 9 ? '9+' : item.badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        <div className={`${sidebarCompact ? 'p-2' : 'p-3'}`}>
          <div
            className={`flex items-center rounded-xl bg-white/5 ${sidebarCompact ? 'justify-center p-2' : 'gap-2.5 px-2.5 py-2'}`}
            title={`${currentUser.name} · ${currentUser.role}`}
          >
            <div className="w-9 h-9 rounded-full bg-brand-600 text-white font-bold flex items-center justify-center text-[11px] flex-shrink-0">
              {currentUser.avatar}
            </div>
            {!sidebarCompact && (
              <>
                <div className="min-w-0 flex-1">
                  <div className="text-[12px] font-semibold text-white truncate">{currentUser.name}</div>
                  <div className="text-[10px] text-slate-400 truncate">{currentUser.role}</div>
                </div>
                <button
                  type="button"
                  onClick={onLogout}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
                  title="Sign out"
                  aria-label="Sign out"
                >
                  <Icon name="logOut" className="w-4 h-4" />
                </button>
              </>
            )}
          </div>
        </div>
      </aside>

      {/* ======================================================================
          MAIN CONTENT AREA
      ====================================================================== */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        
        {/* TOP NAVBAR */}
        <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between flex-shrink-0 z-20">
          {/* Left: Breadcrumbs & Global Search */}
          <div className="flex items-center gap-6 flex-1 max-w-2xl">
            <div className="flex items-center gap-2 text-sm text-slate-600">
              <span className="font-semibold text-brand-700">Legal Department</span>
              <span className="text-slate-300">/</span>
              <span className="capitalize font-medium text-slate-800">{activeTab.replace('-', ' ')}</span>
            </div>

            {/* Global Search Bar */}
            <div className="relative flex-1">
              <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search projects, approval reference numbers, authorities, documents..."
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && globalSearch.trim()) {
                    if (canViewAllApprovals(currentUser)) setActiveTab('all-approvals');
                    else if (canViewMyAssigned(currentUser)) setActiveTab('my-approvals');
                  }
                }}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg pl-9 pr-4 py-1.5 text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-brand-600 focus:bg-white transition"
              />
            </div>
          </div>

          {/* Right: Actions, Notifications & User Switcher */}
          <div className="flex items-center gap-3">
            {(currentUser?.city_groups || []).length > 0 && (
              <span
                className="hidden md:inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-slate-50 text-[11px] font-semibold text-slate-600"
                data-testid="user-location-badge"
                title="Your location. You see only projects and approvals for this location."
              >
                <Icon name="mapPin" className="w-3.5 h-3.5 text-brand-600" />
                {currentUser.city_groups.map(c => c.charAt(0) + c.slice(1).toLowerCase()).join(' · ')}
              </span>
            )}
            {/* Global quick actions — hidden on project profile (that page has the same actions, scoped to the project). */}
            {canCreateApproval(currentUser) && activeTab !== 'project-profile' && (
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setIsNewApprovalModalOpen(true)}
                  className={`${btnPrimary}`}
                >
                  <Icon name="plus" className="w-3.5 h-3.5" />
                  <span>Add approval</span>
                </button>
                <button
                  onClick={() => setIsUploadDocModalOpen(true)}
                  className={btnGhost}
                >
                  <Icon name="paperclip" className="w-3.5 h-3.5" />
                  <span>Upload document</span>
                </button>
              </div>
            )}

            {/* Notification Bell */}
            <div className="relative">
              <button
                onClick={() => setIsNotifOpen(!isNotifOpen)}
                className="relative p-2 rounded-lg text-slate-600 hover:bg-slate-100 transition"
                title="Statutory Notifications & Deadline Alerts"
              >
                <Icon name="bell" className="w-5 h-5" />
                {unreadCount > 0 && (
                  <span className="absolute top-1 right-1 min-w-[1rem] h-4 px-1 bg-blue-600 text-white rounded-full text-[10px] font-bold flex items-center justify-center">
                    {unreadCount}
                  </span>
                )}
              </button>

              {/* Notification Dropdown Drawer */}
              {isNotifOpen && (
                <div className="absolute right-0 mt-2 w-[26rem] max-w-[calc(100vw-1.5rem)] bg-white rounded-xl shadow-2xl border border-slate-200 z-50 overflow-hidden animate-in fade-in slide-in-from-top-2" data-testid="notification-panel">
                  <div className="p-3.5 bg-slate-900 text-white flex items-center justify-between gap-3">
                    <div>
                      <div className="text-xs font-bold uppercase tracking-wider text-slate-300">Statutory Alerts & Actions</div>
                      <div className="text-[11px] text-slate-400" data-testid="notification-unread-text">{unreadCount} Unread Notification{unreadCount === 1 ? '' : 's'}</div>
                    </div>
                    <div className="flex items-center gap-3">
                      {isPrivilegedRole(currentUser) && (
                        <button
                          onClick={runReminderCheck}
                          disabled={runningCheck}
                          title="Run today's due-date and renewal reminder check now (it also runs automatically every day)"
                          className="text-[11px] text-emerald-300 hover:text-white underline disabled:opacity-50"
                          data-testid="run-reminder-check"
                        >
                          {runningCheck ? 'Checking...' : 'Run check now'}
                        </button>
                      )}
                      {unreadCount > 0 && (
                        <button
                          onClick={markAllNotificationsRead}
                          className="text-[11px] text-blue-300 hover:text-white underline"
                          data-testid="mark-all-read"
                        >
                          Mark All Read
                        </button>
                      )}
                    </div>
                  </div>
                  {isPrivilegedRole(currentUser) && (
                    <div className="px-3.5 py-1.5 bg-slate-50 border-b border-slate-100 text-[10px] text-slate-500" data-testid="last-check">
                      {lastCheck
                        ? `Daily reminder check last ran ${formatStamp(lastCheck.started_at)} for ${formatDay(lastCheck.run_date)} (${lastCheck.created_count} new).`
                        : 'The daily reminder check has not run yet.'}
                    </div>
                  )}
                  <div className="px-3.5 py-1.5 border-b border-slate-100 flex items-center gap-2 text-[11px]" data-testid="bell-filters">
                    <button
                      onClick={() => setNotifFilter('all')}
                      data-testid="bell-filter-all"
                      className={`px-2.5 py-0.5 rounded-full font-semibold border ${notifFilter === 'all' ? 'bg-slate-900 text-white border-slate-900' : 'bg-white text-slate-600 border-slate-300'}`}
                    >All</button>
                    <button
                      onClick={() => setNotifFilter('unread')}
                      data-testid="bell-filter-unread"
                      className={`px-2.5 py-0.5 rounded-full font-semibold border ${notifFilter === 'unread' ? 'bg-slate-900 text-white border-slate-900' : 'bg-white text-slate-600 border-slate-300'}`}
                    >Unread</button>
                  </div>
                  <div className="max-h-96 overflow-y-auto divide-y divide-slate-100">
                    {bellNotifications.length === 0 ? (
                      <div className="p-4 text-center text-xs text-slate-400">{notifFilter === 'unread' ? 'No unread notifications' : 'No notifications'}</div>
                    ) : (
                      bellNotifications.map(n => {
                        const tone = NOTIFICATION_TONES[notificationTone(n)];
                        const reminder = isReminderNotification(n);
                        return (
                          <div
                            key={n.id}
                            data-testid="notification-item"
                            data-read={n.is_read ? 'true' : 'false'}
                            onClick={() => openNotification(n)}
                            title={n.message}
                            className="group flex items-stretch text-xs hover:bg-slate-50 cursor-pointer transition"
                          >
                            <span className={`w-1 shrink-0 ${tone.bar}`} aria-hidden="true"></span>
                            <div className="flex-1 min-w-0 px-3 py-2.5">
                              <div className="flex items-center gap-2">
                                <span className={`flex-1 min-w-0 truncate text-[12px] ${n.is_read ? 'font-medium text-slate-600' : 'font-bold text-slate-900'}`}>
                                  {notificationSubject(n)}
                                </span>
                                {!n.is_read && <span className="w-2 h-2 rounded-full bg-blue-600 flex-shrink-0" title="Unread"></span>}
                              </div>
                              <div className="mt-0.5 flex items-center justify-between gap-2">
                                <span className={`text-[11px] font-semibold ${reminder ? tone.text : 'text-slate-400'}`}>
                                  {reminder ? reminderWhen(n).text : formatStamp(n.created_at)}
                                </span>
                                <span className="flex items-center gap-2 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition">
                                  {n.is_read ? (
                                    <button onClick={(e) => { e.stopPropagation(); markNotificationUnread(n); }}
                                            className="text-[11px] font-semibold text-slate-500 hover:text-slate-900" data-testid="mark-unread">Mark unread</button>
                                  ) : (
                                    <button onClick={(e) => { e.stopPropagation(); markNotificationRead(n); }}
                                            className="text-[11px] font-semibold text-slate-500 hover:text-slate-900" data-testid="mark-read">Mark read</button>
                                  )}
                                  <button onClick={(e) => { e.stopPropagation(); dismissNotification(n); }}
                                          className="text-[11px] font-semibold text-slate-500 hover:text-slate-900" data-testid="dismiss-notification">Remove</button>
                                </span>
                              </div>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                  <div className="px-3.5 py-2 bg-slate-50 border-t border-slate-100 text-center">
                    <button
                      onClick={() => { setIsNotifOpen(false); setActiveTab('notifications'); }}
                      className="text-[11px] font-semibold text-blue-700 hover:underline"
                      data-testid="view-all-notifications"
                    >
                      View all notifications and settings
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Signed-in user menu */}
            <div className="relative">
              <button
                onClick={() => setIsUserMenuOpen(!isUserMenuOpen)}
                className="flex items-center gap-2.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 transition"
              >
                <div className="w-6 h-6 rounded-full bg-brand-700 text-white text-[10px] font-bold flex items-center justify-center">
                  {currentUser.avatar}
                </div>
                <div className="text-left hidden sm:block">
                  <div className="text-xs font-semibold text-slate-800 leading-tight">{currentUser.name}</div>
                  <div className="text-[10px] text-slate-500">{currentUser.role}</div>
                </div>
                <Icon name="chevronDown" className="w-3.5 h-3.5 text-slate-400" />
              </button>

              {/* User menu: who is signed in, and sign out */}
              {isUserMenuOpen && (
                <div className="absolute right-0 mt-2 w-72 bg-white rounded-xl shadow-2xl border border-slate-200 z-50 overflow-hidden">
                  <div className="p-3 bg-slate-50 border-b border-slate-200 flex items-center gap-3">
                    <div className={`w-9 h-9 rounded-full flex items-center justify-center text-xs font-bold text-white ${
                      currentUser.role === 'Legal Manager' ? 'bg-brand-600' :
                      currentUser.role === 'Legal Executive' ? 'bg-brand-600' : 'bg-slate-600'
                    }`}>
                      {currentUser.avatar}
                    </div>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-slate-800 truncate">{currentUser.name}</div>
                      <div className="text-[10px] text-slate-500 truncate">{currentUser.department}</div>
                      <div className="text-[10px] text-brand-700 font-semibold">{currentUser.badge}</div>
                    </div>
                  </div>
                  <div className="p-1">
                    <button
                      onClick={() => { setIsUserMenuOpen(false); setIsChangePasswordOpen(true); }}
                      className="w-full text-left p-2.5 rounded-lg text-xs font-medium text-slate-700 hover:bg-slate-50 transition"
                      data-testid="change-password-menu"
                    >
                      Change password
                    </button>
                    <button
                      onClick={() => { setIsUserMenuOpen(false); onLogout(); }}
                      className="w-full text-left p-2.5 rounded-lg text-xs font-medium text-rose-700 hover:bg-rose-50 transition"
                    >
                      Sign out
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* MAIN BODY VIEW ROUTING */}
        <main className="flex-1 overflow-y-auto p-5">
          {activeTab === 'overview' && (
            <OverviewView
              stats={viewStats}
              statsError={statsError}
              statsLoading={statsLoading}
              onRetryStats={() => refreshResources(['stats'])}
              projects={viewProjects}
              approvals={viewApprovals}
              currentUser={currentUser}
              onOpenApproval={openApprovalDetail}
              onRefresh={fetchData}
              onOpenTab={setActiveTab}
              onOpenApprovalsFilter={(filter) => {
                if (!canViewAllApprovals(currentUser)) return;
                setApprovalsNavFilter({ ...filter, from: 'overview', key: Date.now() });
                setActiveTab('all-approvals');
              }}
            />
          )}

          {activeTab === 'projects' && (
            <ProjectsView
              projects={viewProjects}
              onOpenProject={openProjectProfile}
              onNewProject={canCreateProject(currentUser) ? () => setIsNewProjectModalOpen(true) : null}
              onEditProject={canEditProject(currentUser) ? setEditingProject : null}
              addProjectDeniedReason={addProjectDeniedReason(currentUser)}
              globalSearch={globalSearch}
            />
          )}

          {activeTab === 'project-profile' && selectedProjectId && (
            <ProjectProfileView
              projectId={selectedProjectId}
              syncVersion={syncVersion}
              showToast={showToast}
              onBack={() => { setSelectedProjectId(null); setActiveTab('projects'); }}
              onOpenApproval={openApprovalDetail}
              onNewApproval={canCreateApproval(currentUser) ? () => {
                setActiveApprovalForModal({ project_id: selectedProjectId });
                setIsNewApprovalModalOpen(true);
              } : null}
              onUploadDoc={canCreateApproval(currentUser) ? () => {
                setActiveApprovalForModal({ project_id: selectedProjectId });
                setIsUploadDocModalOpen(true);
              } : null}
              onEditProject={canEditProject(currentUser) ? setEditingProject : null}
              onDeleteProject={canEditProject(currentUser) ? async (project) => {
                const result = await sendJson(`/api/projects/${project.id}`, 'DELETE', {});
                if (!result.ok) {
                  showToast(result.error || 'The project could not be deleted.', 'error');
                  return;
                }
                setSelectedProjectId(null);
                setActiveTab('projects');
                syncAfter('project');
                showToast(project ? `Project "${project.name}" deleted.` : 'Project deleted.');
              } : null}
              onRefresh={fetchData}
            />
          )}

          {activeTab === 'all-approvals' && canViewAllApprovals(currentUser) && (
            <AllApprovalsView
              approvals={viewApprovals}
              projects={viewProjects}
              authorities={authorities}
              users={users}
              currentUser={currentUser}
              onOpenApproval={openApprovalDetail}
              onNewApproval={canCreateApproval(currentUser) ? (opts) => {
                setActiveApprovalForModal(opts?.custom ? { custom: true } : null);
                setIsNewApprovalModalOpen(true);
              } : null}
              onStatusChange={(appr) => {
                setActiveApprovalForModal(appr);
                setIsStatusModalOpen(true);
              }}
              onAssign={(appr) => {
                setActiveApprovalForModal(appr);
                setIsAssignModalOpen(true);
              }}
              globalSearch={globalSearch}
              onRefresh={fetchData}
              initialFilters={approvalsNavFilter}
              onBack={approvalsNavFilter?.from === 'overview' ? () => {
                setApprovalsNavFilter(null);
                setActiveTab('overview');
              } : null}
            />
          )}

          {activeTab === 'my-approvals' && canViewMyAssigned(currentUser) && (
            <MyApprovalsView
              approvals={viewApprovals.filter(a => (
                sameUserId(a.assigned_to_id, currentUser.id)
                || (Array.isArray(a.assigned_to_ids) && a.assigned_to_ids.some(id => sameUserId(id, currentUser.id)))
              ))}
              currentUser={currentUser}
              onOpenApproval={openApprovalDetail}
              onStatusChange={(appr) => {
                setActiveApprovalForModal(appr);
                setIsStatusModalOpen(true);
              }}
              onRefresh={fetchData}
            />
          )}

          {activeTab === 'documents' && (
            <DocumentRepositoryView
              documents={viewDocuments}
              projects={viewProjects}
              authorities={authorities}
              approvals={viewApprovals}
              currentUser={currentUser}
              onUploadDoc={() => setIsUploadDocModalOpen(true)}
              onPreviewDoc={(id) => setPreviewDocId(id)}
              onRefresh={fetchData}
              onDocumentChanged={() => syncAfter('document')}
              globalSearch={globalSearch}
              showToast={showToast}
            />
          )}

          {activeTab === 'deadlines' && (
            <DeadlinesView
              deadlines={deadlines}
              onOpenApproval={openApprovalDetail}
              onAddVerifiedDeadline={() => { setRecordDateApprovalId(null); setIsVerifiedDeadlineModalOpen(true); }}
              onRefresh={fetchData}
              currentUser={currentUser}
              onExpedite={(item) => setExpediteApproval(item)}
              onRenewal={(item) => setRenewalApproval(item)}
              onWorkflowChanged={() => syncAfter('workflow')}
              syncVersion={syncVersion}
              showToast={showToast}
            />
          )}

          {activeTab === 'reports' && (
            <ReportsView
              projects={viewProjects}
              authorities={authorities}
              users={users}
              stats={viewStats}
              syncVersion={syncVersion}
              showToast={showToast}
            />
          )}

          {activeTab === 'users-settings' && canManageUsers(currentUser) && (
            <UsersSettingsView
              users={users}
              authorities={authorities}
              currentUser={currentUser}
              onRefresh={fetchData}
              showToast={showToast}
            />
          )}

          {activeTab === 'notifications' && (
            <NotificationsView
              syncVersion={syncVersion}
              onChanged={() => syncAfter('notifications')}
              onOpen={openNotification}
              showToast={showToast}
            />
          )}

          {activeTab === 'audit' && canViewAudit(currentUser) && (
            <AuditView currentUser={currentUser} syncVersion={syncVersion} showToast={showToast} />
          )}
        </main>
      </div>

      <ChatAssistant
        currentUser={currentUser}
        resumeKey={chatResumeKey}
        onOpenApproval={(id) => {
          if (!id) return;
          openedApprovalFromChatRef.current = true;
          setSelectedApprovalId(Number(id));
        }}
      />

      {/* ======================================================================
          SLIDE-OVER / MODAL FOR APPROVAL DETAILS (360-Degree ServiceNow View)
      ====================================================================== */}
      {selectedApprovalId && (
        <ApprovalDetailDrawer
          approvalId={selectedApprovalId}
          currentUser={currentUser}
          users={users}
          onClose={() => {
            setSelectedApprovalId(null);
            if (openedApprovalFromChatRef.current) {
              openedApprovalFromChatRef.current = false;
              setChatResumeKey((k) => k + 1);
            }
          }}
          onStatusChange={(appr) => {
            setActiveApprovalForModal(appr);
            setIsStatusModalOpen(true);
          }}
          onAssign={(appr) => {
            setActiveApprovalForModal(appr);
            setIsAssignModalOpen(true);
          }}
          onUploadDoc={(appr) => {
            setActiveApprovalForModal(appr);
            setIsUploadDocModalOpen(true);
          }}
          onPreviewDoc={(id) => setPreviewDocId(id)}
          onReviewChanged={() => syncAfter('review')}
          onWorkflowChanged={() => syncAfter('workflow')}
          onRecordDate={(appr) => {
            setRecordDateApprovalId(appr.id);
            setIsVerifiedDeadlineModalOpen(true);
          }}
          syncVersion={syncVersion}
          showToast={showToast}
        />
      )}

      {/* ======================================================================
          ACTION MODALS
      ====================================================================== */}
      
      {/* 1. Create New Project Modal */}
      {isNewProjectModalOpen && (
        <CreateProjectModal
          onClose={() => setIsNewProjectModalOpen(false)}
          onSuccess={(project) => {
            setIsNewProjectModalOpen(false);
            syncAfter('project');
            showToast(project ? `Project "${project.name}" (${project.code}) created successfully.` : 'Project created successfully!');
          }}
          currentUser={currentUser}
        />
      )}

      {/* 1b. Edit Project Modal (Legal Manager) */}
      {editingProject && (
        <CreateProjectModal
          project={editingProject}
          onClose={() => setEditingProject(null)}
          onSuccess={(project, result) => {
            setEditingProject(null);
            syncAfter('project');
            const changed = (result && result.changed) || [];
            showToast(changed.length === 0 ? 'No changes to save.'
              : (project ? `Project "${project.name}" updated.` : 'Project updated.'));
          }}
          onDeleted={(project) => {
            setEditingProject(null);
            if (selectedProjectId && Number(selectedProjectId) === Number(project.id)) {
              setSelectedProjectId(null);
              setActiveTab('projects');
            }
            syncAfter('project');
            showToast(project ? `Project "${project.name}" deleted.` : 'Project deleted.');
          }}
          currentUser={currentUser}
        />
      )}

      {/* 2. Create New Approval Request Modal */}
      {isNewApprovalModalOpen && (
        <CreateApprovalModal
          projects={viewProjects}
          authorities={authorities}
          users={users}
          defaultProjectId={activeApprovalForModal?.project_id}
          startCustom={!!activeApprovalForModal?.custom}
          currentUser={currentUser}
          onClose={() => {
            setIsNewApprovalModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsNewApprovalModalOpen(false);
            setActiveApprovalForModal(null);
            syncAfter('approval');
            showToast("Statutory approval request created successfully!");
          }}
        />
      )}

      {/* 3. Status Transition Modal (ServiceNow Style) */}
      {isStatusModalOpen && activeApprovalForModal && (
        <StatusTransitionModal
          approval={activeApprovalForModal}
          currentUser={currentUser}
          onClose={() => {
            setIsStatusModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsStatusModalOpen(false);
            setActiveApprovalForModal(null);
            syncAfter('approval');
            showToast("Approval workflow status updated successfully!");
          }}
        />
      )}

      {/* 4. Reassign Approval Modal */}
      {isAssignModalOpen && activeApprovalForModal && (
        <ReassignModal
          approval={activeApprovalForModal}
          users={users}
          currentUser={currentUser}
          onClose={() => {
            setIsAssignModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsAssignModalOpen(false);
            setActiveApprovalForModal(null);
            syncAfter('assignment');
            showToast("Approval reassigned successfully!");
          }}
        />
      )}

      {/* 5. Upload Document Modal */}
      {isUploadDocModalOpen && (
        <UploadDocumentModal
          projects={viewProjects}
          approvals={viewApprovals.filter(a => canModifyApproval(currentUser, a))}
          defaultProjectId={activeApprovalForModal?.project_id}
          defaultApprovalId={activeApprovalForModal?.id}
          currentUser={currentUser}
          onClose={() => {
            setIsUploadDocModalOpen(false);
            setActiveApprovalForModal(null);
          }}
          onSuccess={() => {
            setIsUploadDocModalOpen(false);
            setActiveApprovalForModal(null);
            syncAfter('document');
            showToast("Document uploaded and linked successfully!");
          }}
        />
      )}

      {/* 6. High Fidelity Document Preview Modal */}
      {previewDocId && (
        <DocumentPreviewModal
          docId={previewDocId}
          onClose={() => setPreviewDocId(null)}
          currentUser={currentUser}
          showToast={showToast}
          onVerifySuccess={() => {
            syncAfter('document');
            showToast("Document verification status updated!");
          }}
        />
      )}

      {/* 7. Record Verified Statutory Deadline Modal (Section 6 Requirement) */}
      {isVerifiedDeadlineModalOpen && (
        <VerifiedDeadlineModal
          approvals={approvals.filter(a => canModifyApproval(currentUser, a))}
          defaultApprovalId={recordDateApprovalId}
          currentUser={currentUser}
          onClose={() => { setIsVerifiedDeadlineModalOpen(false); setRecordDateApprovalId(null); }}
          onSuccess={() => {
            setIsVerifiedDeadlineModalOpen(false);
            setRecordDateApprovalId(null);
            syncAfter('workflow');
            showToast("Verified regulatory date recorded!");
          }}
        />
      )}

      {/* 8. Expedite Case (Deadlines page) */}
      {expediteApproval && (
        <ExpediteModal
          approval={expediteApproval}
          currentUser={currentUser}
          showToast={showToast}
          onClose={() => setExpediteApproval(null)}
          onSuccess={() => {
            setExpediteApproval(null);
            syncAfter('workflow');
          }}
        />
      )}

      {/* 9. File / manage a certificate renewal (Deadlines page) */}
      {renewalApproval && (
        <RenewalModal
          approval={renewalApproval}
          currentUser={currentUser}
          showToast={showToast}
          syncVersion={syncVersion}
          onClose={() => setRenewalApproval(null)}
          onChanged={() => syncAfter('workflow')}
        />
      )}

    </div>
  );
}

// ============================================================================
// 5. VIEW COMPONENT: DASHBOARD / OVERVIEW
// ============================================================================
function OverviewView({ stats, statsError, statsLoading, onRetryStats, projects, approvals, currentUser, onOpenApproval, onRefresh, onOpenTab, onOpenApprovalsFilter }) {
  const isExec = currentUser && currentUser.role === 'Legal Executive';
  const [statsProjectId, setStatsProjectId] = useState('ALL');
  const projectOptions = useMemo(
    () => (projects || []).slice().sort((a, b) => (a.name || '').localeCompare(b.name || '')),
    [projects]);
  const scopedApprovals = useMemo(() => {
    const rows = approvals || [];
    if (statsProjectId === 'ALL') return rows;
    return rows.filter(a => String(a.project_id) === String(statsProjectId));
  }, [approvals, statsProjectId]);
  const scopedStatusDistribution = useMemo(() => {
    if (statsProjectId === 'ALL' && stats && stats.status_distribution) {
      return stats.status_distribution;
    }
    const dist = {};
    scopedApprovals.forEach(a => {
      const st = a.current_status || 'Unknown';
      dist[st] = (dist[st] || 0) + 1;
    });
    return dist;
  }, [scopedApprovals, stats, statsProjectId]);
  const scopedAuthorityStats = useMemo(() => {
    if (statsProjectId === 'ALL') return (stats && stats.authority_stats) || [];
    const byId = {};
    scopedApprovals.forEach(a => {
      const id = a.authority_id;
      if (id == null) return;
      const key = String(id);
      if (!byId[key]) {
        byId[key] = {
          id,
          code: a.authority_code,
          short_name: a.authority_short_name || a.authority_code || `Authority ${id}`,
          total_approvals: 0,
          approved_count: 0,
        };
      }
      byId[key].total_approvals += 1;
      if (a.current_status === 'Approved') byId[key].approved_count += 1;
    });
    return Object.values(byId).sort((a, b) => b.total_approvals - a.total_approvals);
  }, [scopedApprovals, stats, statsProjectId]);
  const scopedApprovalCount = statsProjectId === 'ALL'
    ? ((stats && stats.kpis && stats.kpis.total_approvals) || scopedApprovals.length)
    : scopedApprovals.length;
  const selectedProjectLabel = statsProjectId === 'ALL'
    ? 'All projects'
    : (projectOptions.find(p => String(p.id) === String(statsProjectId))?.name || 'Selected project');
  // One project selected: the server counts it with the same rules as the Deadlines page.
  const [projectKpis, setProjectKpis] = useState(null);
  useEffect(() => {
    if (statsProjectId === 'ALL') { setProjectKpis(null); return undefined; }
    let ignore = false;
    setProjectKpis(null);
    apiGet(`/api/stats?project_id=${encodeURIComponent(statsProjectId)}`)
      .then(body => { if (!ignore) setProjectKpis(body.kpis || {}); })
      .catch(() => { if (!ignore) setProjectKpis({}); });
    return () => { ignore = true; };
  }, [statsProjectId, stats]);
  const scopedKpis = statsProjectId === 'ALL' ? null : (projectKpis || {});

  if (!stats) {
    // Nothing to show yet: either still loading, or the load failed and the user needs to know.
    if (statsError && !statsLoading) {
      return (
        <div className="max-w-xl mx-auto mt-12 p-6 bg-white border border-red-200 rounded-xl shadow-sm text-center" role="alert" data-testid="dashboard-error">
          <Icon name="alertTriangle" className="w-8 h-8 text-red-500 mx-auto mb-2" />
          <h2 className="text-sm font-bold text-slate-900">Dashboard metrics could not be loaded</h2>
          <p className="text-xs text-slate-600 mt-1 break-words">{statsError}</p>
          <button
            onClick={onRetryStats}
            className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-lg text-xs font-semibold shadow-sm transition"
          >
            <Icon name="refreshCw" className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      );
    }
    return (
      <div className="p-8 text-center text-slate-500" data-testid="dashboard-loading">
        <Icon name="refreshCw" className="w-5 h-5 mx-auto mb-2 animate-spin" />
        Loading dashboard metrics...
      </div>
    );
  }

  const kpis = scopedKpis || stats.kpis || {};
  const showProjectFilter = isPrivilegedRole(currentUser);
  const projectFilterValue = statsProjectId === 'ALL' ? 'ALL' : String(statsProjectId);
  const openStatusSlice = (slice) => {
    if (!onOpenApprovalsFilter || !slice || !slice.value) return;
    onOpenApprovalsFilter({
      status: slice.label,
      projectId: projectFilterValue,
      authorityId: 'ALL',
    });
  };
  const openAuthoritySlice = (slice) => {
    if (!onOpenApprovalsFilter || !slice || !slice.value) return;
    onOpenApprovalsFilter({
      status: 'ALL',
      projectId: projectFilterValue,
      authorityId: slice.authorityId != null ? String(slice.authorityId) : 'ALL',
    });
  };

  const totalApprovals = kpis.total_approvals || 0;
  const overdueCount = kpis.overdue_approvals || 0;
  const openCount = kpis.pending_approvals || 0;
  const upcomingCount = kpis.upcoming_deadlines || 0;
  const approvedCount = kpis.approved_approvals || 0;
  const renewalsDue = kpis.renewals_due || 0;
  const renewalOverdue = kpis.renewal_overdue || 0;
  const renewalDueSoon = kpis.renewal_due_soon || 0;
  const expiredCerts = kpis.expired_certificates || 0;
  const attentionCount = (stats.immediate_attention || []).length;
  const openShare = totalApprovals > 0 ? Math.min(100, Math.round((openCount / totalApprovals) * 100)) : 0;
  const heroIsOverdue = overdueCount > 0 || renewalOverdue > 0;
  // Number colours encode meaning: critical → watch → flow → done (zeros stay soft tint).
  const metricValClass = (kind, n) => {
    const active = (n || 0) > 0;
    if (kind === 'critical') return active ? 'text-rose-600' : 'text-rose-300';
    if (kind === 'watch') return active ? 'text-amber-600' : 'text-amber-300';
    if (kind === 'flow') return active ? 'text-sky-600' : 'text-sky-300';
    if (kind === 'done') return active ? 'text-emerald-600' : 'text-emerald-300';
    if (kind === 'quiet') return active ? 'text-stone-600' : 'text-stone-300';
    return active ? 'text-slate-800' : 'text-slate-300';
  };
  const metricIconWrap = (kind, n) => {
    const active = (n || 0) > 0;
    if (kind === 'critical') return active ? 'bg-rose-50 border-rose-200 text-rose-600' : 'bg-rose-50/60 border-rose-100 text-rose-300';
    if (kind === 'watch') return active ? 'bg-amber-50 border-amber-200 text-amber-600' : 'bg-amber-50/60 border-amber-100 text-amber-300';
    if (kind === 'flow') return active ? 'bg-sky-50 border-sky-200 text-sky-600' : 'bg-sky-50/60 border-sky-100 text-sky-300';
    if (kind === 'done') return active ? 'bg-emerald-50 border-emerald-200 text-emerald-600' : 'bg-emerald-50/60 border-emerald-100 text-emerald-300';
    if (kind === 'quiet') return active ? 'bg-stone-100 border-stone-200 text-stone-600' : 'bg-stone-50 border-stone-100 text-stone-300';
    return 'bg-slate-50 border-slate-100 text-slate-500';
  };
  const metricRows = [
    {
      label: 'Submission delayed',
      detail: 'Not filed by official deadline',
      val: overdueCount,
      icon: 'alertTriangle',
      kind: 'critical',
      onClick: () => onOpenTab && onOpenTab('deadlines'),
    },
    {
      label: 'Submission due soon',
      detail: 'Unfiled · deadline in 30 days',
      val: upcomingCount,
      icon: 'deadlines',
      kind: 'watch',
      onClick: () => onOpenTab && onOpenTab('deadlines'),
    },
    {
      label: 'Authority clearances',
      detail: 'Still in workflow',
      val: openCount,
      icon: 'clock',
      kind: 'flow',
      onClick: () => onOpenTab && onOpenTab(isExec ? 'my-approvals' : 'all-approvals'),
    },
    {
      label: 'Approved',
      detail: 'Cleared',
      val: approvedCount,
      icon: 'checkCircle',
      kind: 'done',
      onClick: () => {
        if (isExec) {
          onOpenTab && onOpenTab('my-approvals');
          return;
        }
        onOpenApprovalsFilter && onOpenApprovalsFilter({
          status: 'Approved',
          projectId: projectFilterValue,
          authorityId: 'ALL',
        });
      },
    },
  ];

  return (
    <div className="space-y-6 w-full" data-testid="overview-minimal">
      {statsError && (
        <div className="flex items-center justify-between gap-3 px-4 py-2.5 bg-amber-50/80 border border-amber-200/80 rounded-2xl text-xs text-amber-900" role="alert" data-testid="dashboard-stale">
          <span>Could not refresh metrics ({statsError}). Figures may be out of date.</span>
          <button
            onClick={onRetryStats}
            disabled={statsLoading}
            className="shrink-0 px-3 py-1 bg-white border border-amber-200 hover:bg-amber-50 rounded-lg font-semibold disabled:opacity-50"
          >
            {statsLoading ? 'Retrying…' : 'Retry'}
          </button>
        </div>
      )}

      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[1.75rem] sm:text-[2rem] font-semibold text-slate-950 tracking-tight leading-none">
            Overview
          </h1>
          <p className="text-[13px] text-slate-500 mt-2">
            {selectedProjectLabel}
            {' · '}
            {totalApprovals} approval{totalApprovals === 1 ? '' : 's'}
            {statsProjectId === 'ALL' ? ` · ${kpis.total_projects || 0} projects` : ''}
            {isExec ? ` · ${currentUser.name}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {showProjectFilter && (
            <label className="flex items-center gap-2 text-xs text-slate-500" data-testid="overview-project-filter-wrap">
              <span className="font-medium whitespace-nowrap">Project</span>
              <select
                value={statsProjectId}
                onChange={(e) => setStatsProjectId(e.target.value)}
                className="bg-white border border-slate-200/90 rounded-xl px-3 py-2 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-300 min-w-[14rem] max-w-[20rem] shadow-sm"
                data-testid="overview-project-filter"
              >
                <option value="ALL">All projects</option>
                {projectOptions.map(p => (
                  <option key={p.id} value={String(p.id)}>{p.code ? `${p.code} — ${p.name}` : p.name}</option>
                ))}
              </select>
            </label>
          )}
          <RefreshButton onClick={onRefresh} />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <button
          type="button"
          onClick={() => onOpenTab && onOpenTab(heroIsOverdue ? 'deadlines' : (isExec ? 'my-approvals' : 'all-approvals'))}
          className={`lg:col-span-5 text-left rounded-2xl border shadow-[0_1px_2px_rgba(15,23,42,0.04)] p-5 sm:p-6 transition ${
            heroIsOverdue
              ? 'bg-gradient-to-br from-rose-50 via-white to-white border-rose-200/90 hover:border-rose-300'
              : 'bg-gradient-to-br from-sky-50 via-white to-white border-sky-200/80 hover:border-sky-300'
          }`}
          data-testid="overview-hero-metric"
        >
          <div className="flex items-start justify-between gap-3">
            <div className={`text-[12px] font-semibold ${heroIsOverdue ? 'text-rose-700' : 'text-sky-700'}`}>
              {heroIsOverdue
                ? (renewalOverdue > 0 && overdueCount === 0 ? 'Renewal overdue' : 'Needs action')
                : 'Authority clearances'}
            </div>
            {heroIsOverdue && (
              <span className="text-[11px] font-semibold text-rose-700 bg-rose-100 border border-rose-200 rounded-full px-2.5 py-0.5">
                Act now
              </span>
            )}
          </div>
          <div className={`mt-3 text-4xl sm:text-5xl font-bold tracking-tight tabular-nums ${
            heroIsOverdue ? 'text-rose-600' : 'text-sky-600'
          }`}>
            {heroIsOverdue ? (overdueCount + renewalOverdue) : openCount}
          </div>
          <p className="mt-2 text-[13px] text-slate-500">
            {heroIsOverdue
              ? (
                <>
                  <span className="font-semibold text-rose-600">{overdueCount}</span>
                  {' '}submission delayed ·{' '}
                  <span className="font-semibold text-rose-600">{renewalOverdue}</span>
                  {' '}renewal overdue
                </>
              )
              : (
                <>
                  <span className="font-semibold text-sky-600">{openShare}%</span>
                  {` of ${totalApprovals || 0} approvals still in workflow`}
                </>
              )}
          </p>
          <div className={`mt-5 h-2 rounded-full overflow-hidden ${heroIsOverdue ? 'bg-rose-100' : 'bg-sky-100'}`}>
            <div
              className={`h-full rounded-full transition-all ${heroIsOverdue ? 'bg-rose-500' : 'bg-sky-500'}`}
              style={{ width: `${heroIsOverdue
                ? (totalApprovals > 0 ? Math.min(100, Math.round(((overdueCount + renewalOverdue) / totalApprovals) * 100)) : 0)
                : openShare}%` }}
            />
          </div>
          {(kpis.rejected_approvals || 0) > 0 && (
            <p className="mt-3 text-[12px] text-slate-500">
              <span className="font-semibold text-rose-600">{kpis.rejected_approvals}</span> rejected on record
            </p>
          )}
        </button>

        <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.04)] overflow-hidden">
          <div className="divide-y divide-slate-100">
            {metricRows.map((row) => (
              <button
                key={row.label}
                type="button"
                onClick={row.onClick}
                className="w-full flex items-center gap-3 px-5 py-3.5 text-left hover:bg-slate-50/80 transition"
              >
                <span className={`w-9 h-9 rounded-xl border flex items-center justify-center shrink-0 ${metricIconWrap(row.kind, row.val)}`}>
                  <Icon name={row.icon} className="w-4 h-4" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold text-slate-900">{row.label}</span>
                  <span className="block text-[12px] text-slate-500 mt-0.5">{row.detail}</span>
                </span>
                <span className={`text-2xl font-bold tabular-nums tracking-tight ${metricValClass(row.kind, row.val)}`}>{row.val}</span>
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-orange-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.04)] overflow-hidden" data-testid="renewal-tracker-overview">
        <div className="px-5 pt-5 pb-3 flex items-center justify-between gap-3 border-b border-orange-100/80 bg-gradient-to-r from-orange-50/80 to-white">
          <div>
            <h2 className="text-[15px] font-semibold text-slate-950 tracking-tight">Renewal Tracker</h2>
            <p className="text-[12px] text-slate-500 mt-0.5">
              Certificate renewals — separate from submission deadlines
            </p>
          </div>
          <button
            type="button"
            onClick={() => onOpenTab && onOpenTab('deadlines')}
            className="text-[12px] font-semibold text-orange-800 hover:text-orange-950 inline-flex items-center gap-1"
          >
            Open tracker
            <Icon name="externalLink" className="w-3.5 h-3.5" />
          </button>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 divide-x divide-y lg:divide-y-0 divide-orange-100">
          {[
            { label: 'Renewal overdue', val: renewalOverdue, kind: 'critical', hint: 'Past renewal / validity date' },
            { label: 'Due soon', val: renewalDueSoon, kind: 'watch', hint: 'Within 30 days' },
            { label: 'Upcoming', val: Math.max(0, (kpis.renewal_upcoming || 0)), kind: 'flow', hint: 'Within 90 days' },
            { label: 'Expired certificates', val: expiredCerts, kind: 'quiet', hint: 'Status = Expired' },
          ].map((cell) => (
            <button
              key={cell.label}
              type="button"
              onClick={() => onOpenTab && onOpenTab('deadlines')}
              className="text-left px-5 py-4 hover:bg-orange-50/50 transition"
            >
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{cell.label}</div>
              <div className={`mt-1 text-3xl font-bold tabular-nums tracking-tight ${metricValClass(cell.kind, cell.val)}`}>{cell.val}</div>
              <div className="text-[11px] text-slate-500 mt-0.5">{cell.hint}</div>
            </button>
          ))}
        </div>
        <div className="px-5 py-2.5 bg-slate-50 border-t border-slate-100 text-[11px] text-slate-500">
          {renewalsDue} certificate{renewalsDue === 1 ? '' : 's'} on the renewal watchlist · submission delays are listed separately above
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.04)] overflow-hidden" data-testid="immediate-attention">
          <div className="px-5 pt-5 pb-3 flex items-center justify-between gap-3">
            <h2 className="text-[15px] font-semibold text-slate-950 tracking-tight">Needs attention</h2>
            <button
              type="button"
              onClick={() => onOpenTab && onOpenTab('deadlines')}
              className="text-[12px] font-semibold text-slate-500 hover:text-slate-900 inline-flex items-center gap-1"
            >
              View all
              <Icon name="externalLink" className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="max-h-[26rem] overflow-y-auto">
            {attentionCount === 0 ? (
              <div className="px-5 pb-6 pt-2 flex items-start gap-3">
                <span className="w-9 h-9 rounded-full bg-emerald-50 text-emerald-700 flex items-center justify-center shrink-0">
                  <Icon name="checkCircle" className="w-4 h-4" />
                </span>
                <div>
                  <div className="text-[15px] font-semibold text-slate-950">Nothing open</div>
                  <p className="text-[13px] text-slate-500 mt-1 leading-relaxed">
                    {isExec
                      ? 'No overdue, clarification, or approaching deadlines on your assigned cases.'
                      : 'No overdue deadlines, clarifications, or approaching statutory dates right now.'}
                  </p>
                </div>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {stats.immediate_attention.map(item => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onOpenApproval(item.id)}
                    className="w-full px-5 py-3.5 text-left hover:bg-slate-50/80 transition flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className={`w-2 h-2 rounded-full shrink-0 ${
                          item.urgency_badge === 'danger' ? 'bg-rose-500' :
                          item.urgency_badge === 'warning' ? 'bg-amber-500' : 'bg-slate-300'
                        }`} />
                        <span className="text-[13px] font-semibold text-slate-950 truncate">{item.approval_type}</span>
                      </div>
                      <div className="mt-1 text-[12px] text-slate-500 truncate pl-4">
                        {item.project_name}
                        {item.attention_reason ? ` · ${item.attention_reason}` : ''}
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="text-[12px] font-medium text-slate-700">{displayDate(item.official_deadline, '—')}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5">{item.current_status}</div>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.04)] overflow-hidden" data-testid="recent-activity">
          <div className="px-5 pt-5 pb-3 flex items-center justify-between gap-3">
            <h2 className="text-[15px] font-semibold text-slate-950 tracking-tight">Recent movement</h2>
            <button
              type="button"
              onClick={() => onOpenTab && onOpenTab(isExec ? 'my-approvals' : 'all-approvals')}
              className="text-[12px] font-semibold text-slate-500 hover:text-slate-900 inline-flex items-center gap-1"
            >
              View all
              <Icon name="externalLink" className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="max-h-[26rem] overflow-y-auto divide-y divide-slate-100">
            {(stats.recent_activities || []).length === 0 ? (
              <div className="px-5 pb-6 text-[13px] text-slate-500">No recent activity.</div>
            ) : (stats.recent_activities || []).slice(0, 12).map((act, idx) => (
              <div key={idx} className="px-5 py-3.5 flex items-start gap-3">
                <span className="w-8 h-8 rounded-lg bg-slate-50 border border-slate-100 flex items-center justify-center text-slate-500 shrink-0 mt-0.5">
                  <Icon name="clock" className="w-3.5 h-3.5" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline justify-between gap-2">
                    <div className="text-[13px] font-semibold text-slate-950 truncate">{act.user_name || 'System'}</div>
                    <div className="text-[11px] text-slate-400 shrink-0 tabular-nums">{formatStamp(act.created_at)}</div>
                  </div>
                  <div className="text-[12px] text-slate-600 mt-0.5 leading-snug">{act.details}</div>
                  {act.project_name && (
                    <div className="text-[11px] text-slate-400 mt-1 truncate">{act.project_name}</div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {showProjectFilter && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4" data-testid="overview-pie-charts">
          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.04)] p-5">
            <div className="flex items-center justify-between gap-2 mb-4">
              <div>
                <h3 className="text-[15px] font-semibold text-slate-950 tracking-tight">By status</h3>
                <p className="text-[12px] text-slate-500 mt-0.5">{selectedProjectLabel}</p>
              </div>
              <span className="text-[11px] font-medium text-slate-500 tabular-nums">{scopedApprovalCount}</span>
            </div>
            <div className="flex flex-col sm:flex-row items-center gap-4">
              <PieChart
                size={132}
                onSliceClick={openStatusSlice}
                slices={Object.entries(scopedStatusDistribution).map(([st, count]) => ({
                  label: st, value: count, color: STATUS_PIE_COLORS[st] || '#94a3b8', filterType: 'status',
                }))}
              />
              <ul className="flex-1 w-full space-y-0.5 max-h-40 overflow-y-auto text-[12px]">
                {Object.entries(scopedStatusDistribution).map(([st, count]) => {
                  const pct = scopedApprovalCount > 0 ? Math.round((count / scopedApprovalCount) * 100) : 0;
                  return (
                    <li key={st}>
                      <button
                        type="button"
                        onClick={() => openStatusSlice({ label: st, value: count })}
                        disabled={!count}
                        className="w-full flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-slate-50 disabled:opacity-40"
                      >
                        <span className="flex items-center gap-2 min-w-0">
                          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: STATUS_PIE_COLORS[st] || '#94a3b8' }} />
                          <span className="truncate text-slate-700">{st}</span>
                        </span>
                        <span className="tabular-nums text-slate-500 whitespace-nowrap">{count} · {pct}%</span>
                      </button>
                    </li>
                  );
                })}
                {scopedApprovalCount === 0 && (
                  <li className="text-slate-400 px-2 py-1">No approvals for this project.</li>
                )}
              </ul>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-[0_1px_2px_rgba(15,23,42,0.04)] p-5">
            <div className="mb-4">
              <h3 className="text-[15px] font-semibold text-slate-950 tracking-tight">By authority</h3>
              <p className="text-[12px] text-slate-500 mt-0.5">{selectedProjectLabel}</p>
            </div>
            <div className="flex flex-col sm:flex-row items-center gap-4">
              <PieChart
                size={132}
                onSliceClick={openAuthoritySlice}
                slices={scopedAuthorityStats.map((auth, i) => ({
                  label: auth.short_name,
                  value: auth.total_approvals || 0,
                  color: AUTHORITY_PIE_COLORS[i % AUTHORITY_PIE_COLORS.length],
                  authorityId: auth.id,
                  filterType: 'authority',
                }))}
              />
              <ul className="flex-1 w-full space-y-0.5 max-h-40 overflow-y-auto text-[12px]">
                {scopedAuthorityStats.map((auth, i) => {
                  const total = auth.total_approvals || 0;
                  const all = scopedAuthorityStats.reduce((s, a) => s + (a.total_approvals || 0), 0) || 1;
                  const pct = Math.round((total / all) * 100);
                  return (
                    <li key={auth.id}>
                      <button
                        type="button"
                        onClick={() => openAuthoritySlice({ label: auth.short_name, value: total, authorityId: auth.id })}
                        disabled={!total}
                        className="w-full flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-slate-50 disabled:opacity-40"
                      >
                        <span className="flex items-center gap-2 min-w-0">
                          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: AUTHORITY_PIE_COLORS[i % AUTHORITY_PIE_COLORS.length] }} />
                          <AuthorityLabel code={auth.code} name={auth.short_name} size="xs" className="min-w-0" />
                        </span>
                        <span className="tabular-nums text-slate-500 whitespace-nowrap">{total} · {pct}%</span>
                      </button>
                    </li>
                  );
                })}
                {scopedAuthorityStats.length === 0 && (
                  <li className="text-slate-400 px-2 py-1">No authority volume for this project.</li>
                )}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 6. VIEW COMPONENT: PROJECT DIRECTORY & MANAGEMENT
// ============================================================================
// The five project stages and what each one means (used on the Projects page and in the project form).
function ProjectStageGuide({ current }) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4" data-testid="project-stage-guide">
      <div className="text-xs font-bold text-slate-900 uppercase tracking-wider mb-2">What the project stages mean</div>
      <dl className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3 text-xs">
        {Object.entries(PROJECT_STAGE_INFO).map(([stage, meaning], i) => (
          <div key={stage} data-testid="project-stage-item"
               className={`rounded-lg border p-3 ${current === stage ? 'border-brand-600 bg-brand-50/40' : 'border-slate-200 bg-slate-50/60'}`}>
            <dt className="font-bold text-slate-900">{i + 1}. {stage}</dt>
            <dd className="text-slate-600 mt-1 leading-snug">{meaning}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function ProjectsView({ projects, onOpenProject, onNewProject, onEditProject, addProjectDeniedReason, globalSearch }) {
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [showStageGuide, setShowStageGuide] = useState(false);
  const [searchTerm, setSearchTerm] = useState(globalSearch || '');

  const filteredProjects = useMemo(() => {
    return projects.filter(p => {
      const q = searchTerm.toLowerCase();
      const matchSearch = searchTerm === '' ||
        p.name.toLowerCase().includes(q) ||
        p.code.toLowerCase().includes(q) ||
        p.location.toLowerCase().includes(q) ||
        (p.project_manager && p.project_manager.toLowerCase().includes(q)) ||
        (p.rera_number && p.rera_number.toLowerCase().includes(q));

      const matchStatus = statusFilter === 'ALL' || p.status === statusFilter;
      return matchSearch && matchStatus;
    });
  }, [projects, searchTerm, statusFilter]);

  return (
    <div className="space-y-5" data-testid="project-directory">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Project Directory</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            {filteredProjects.length} of {projects.length} project{projects.length === 1 ? '' : 's'}
          </p>
        </div>
        {onNewProject && (
          <div className="flex flex-col items-start sm:items-end gap-1">
            <button
              onClick={onNewProject}
              disabled={!!addProjectDeniedReason}
              title={addProjectDeniedReason || 'Register a new construction project'}
              className={`${btnPrimary} disabled:bg-slate-300 disabled:cursor-not-allowed disabled:border-slate-300`}
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>New Project</span>
            </button>
            {addProjectDeniedReason && (
              <span className="text-[11px] text-slate-500" data-testid="add-project-denied">{addProjectDeniedReason}</span>
            )}
          </div>
        )}
      </div>

      <div className="flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-center">
        <div className="relative flex-1 sm:max-w-md">
          <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Search name, location, code, RERA..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full bg-white border border-slate-200 rounded-lg pl-9 pr-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-brand-600"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Project stage"
          className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-brand-600"
        >
          <option value="ALL">All stages</option>
          {Object.keys(PROJECT_STAGE_INFO).map(stage => <option key={stage} value={stage}>{stage}</option>)}
        </select>
        <button type="button" onClick={() => setShowStageGuide(v => !v)} data-testid="stage-guide-toggle"
                className="text-xs font-semibold text-brand-600 hover:text-brand-800 whitespace-nowrap self-center">
          {showStageGuide ? 'Hide stages' : 'Stage guide'}
        </button>
      </div>

      {showStageGuide && <ProjectStageGuide />}

      {filteredProjects.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-10 text-center text-xs text-slate-500" data-testid="project-directory-empty">
          No projects match your search or stage filter.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3" data-testid="project-directory-grid">
          {filteredProjects.map(p => {
            const rate = p.completion_rate || 0;
            const barTone = rate >= 80 ? 'bg-emerald-400' : rate >= 40 ? 'bg-amber-400' : 'bg-rose-400';
            const cover = p.cover_available && p.cover_url ? p.cover_url : null;
            return (
              <div
                key={p.id}
                role="button"
                tabIndex={0}
                onClick={() => onOpenProject(p.id)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenProject(p.id); } }}
                data-testid="project-card"
                className="relative min-h-[17.5rem] rounded-xl border border-slate-200 hover:border-brand-300 hover:shadow-lg transition cursor-pointer overflow-hidden group focus:outline-none focus:ring-2 focus:ring-brand-600 bg-slate-800"
                style={cover ? {
                  backgroundImage: `url('${cover}')`,
                  backgroundSize: 'cover',
                  backgroundPosition: 'center',
                } : {
                  backgroundImage: 'linear-gradient(145deg, #334155 0%, #0f172a 55%, #1e293b 100%)',
                }}
              >
                {/* Full-card scrim so type stays readable over the photo */}
                <div
                  className="absolute inset-0 pointer-events-none"
                  style={{
                    background: cover
                      ? 'linear-gradient(180deg, rgba(15,23,42,0.35) 0%, rgba(15,23,42,0.55) 42%, rgba(15,23,42,0.88) 100%)'
                      : 'linear-gradient(180deg, rgba(15,23,42,0.15) 0%, rgba(15,23,42,0.55) 100%)',
                  }}
                  aria-hidden="true"
                />

                <div className="relative z-[1] flex flex-col h-full min-h-[17.5rem] p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="text-[16px] font-bold text-white leading-snug line-clamp-2 drop-shadow-sm group-hover:underline decoration-white/40">
                        {p.name}
                      </h3>
                      <p className="text-[11px] text-white/85 truncate mt-1">{p.location}</p>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span
                        className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white/95 text-slate-800 shadow-sm"
                        title={PROJECT_STAGE_INFO[p.status]}
                      >
                        {p.status}
                      </span>
                      {onEditProject && (
                        <button
                          type="button"
                          onClick={(e) => { e.stopPropagation(); onEditProject(p); }}
                          data-testid="edit-project"
                          className="text-[11px] font-semibold text-white/90 hover:text-white px-2 py-0.5 rounded-full bg-black/35 hover:bg-black/50 border border-white/20"
                          title="Edit project / cover photo"
                        >
                          Edit
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="mt-auto pt-6 space-y-3">
                    <div>
                      <div className="text-[10px] font-bold uppercase tracking-wide text-white/65">Manager</div>
                      <div className="text-xs font-semibold text-white truncate mt-0.5 drop-shadow-sm">
                        {p.project_manager || '—'}
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="text-white/70 font-medium">Statutory clearances</span>
                        <span className="font-mono font-bold text-white">
                          {p.approved_count || 0} / {p.total_approvals || 0}
                          <span className="text-white/60 font-medium"> ({rate}%)</span>
                        </span>
                      </div>
                      <div className="w-full bg-white/20 h-1.5 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all ${barTone}`}
                          style={{ width: `${rate}%` }}
                        />
                      </div>
                    </div>

                    <div className="flex items-center justify-between text-[11px] pt-1 border-t border-white/15">
                      <span className="font-mono text-white/75">Started: {displayDate(p.start_date)}</span>
                      <span className="font-semibold text-white group-hover:translate-x-0.5 transition inline-flex items-center gap-1">
                        <span>Open Profile</span>
                        <Icon name="arrowRight" className="w-3.5 h-3.5" />
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 7. VIEW COMPONENT: COMPLETE PROJECT PROFILE (Section 2 Requirement)
// ============================================================================
function ProjectProfileView({ projectId, syncVersion, showToast, onBack, onOpenApproval, onNewApproval, onUploadDoc, onEditProject, onDeleteProject, onRefresh }) {
  const [projectData, setProjectData] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [activeTab, setActiveTab] = useState('approvals'); // 'approvals' | 'documents' | 'timeline'
  const [deleting, setDeleting] = useState(false);

  // The profile keeps its own copy of the project, so it refetches whenever the project
  // changes or App reports that something changed (syncVersion). The previous data stays on
  // screen while the refetch runs; the ignore flag drops responses from superseded requests.
  useEffect(() => {
    let ignore = false;
    apiGet(`/api/projects/${projectId}`)
      .then(d => {
        if (ignore) return;
        setProjectData(d);
        setLoadError(null);
      })
      .catch(err => {
        if (ignore) return;
        console.error(err);
        setLoadError(err.message);
        showToast(`Could not load project profile: ${err.message}`, 'error');
      });
    return () => { ignore = true; };
  }, [projectId, syncVersion]);

  // Never show another project's data while this one is loading or has failed to load.
  if (!projectData || Number(projectData.id) !== Number(projectId)) {
    if (loadError) {
      return (
        <div className="p-8 text-center space-y-3">
          <div className="text-sm text-rose-700">Could not load the project profile: {loadError}</div>
          <button onClick={onRefresh} className="px-3 py-1.5 bg-brand-600 text-white rounded-lg text-xs font-semibold">Retry</button>
        </div>
      );
    }
    return <div className="p-8 text-center text-slate-500">Loading project profile...</div>;
  };

  return (
    <div className="space-y-5">
      {/* Back button & Action Header */}
      <div className="flex items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <button
          onClick={onBack}
          className="flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 transition"
        >
          <Icon name="chevronRight" className="w-4 h-4 rotate-180" />
          <span>Back to Project Directory</span>
        </button>
        <div className="flex items-center gap-2">
          {onUploadDoc && (
            <button
              onClick={onUploadDoc}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-semibold"
            >
              <Icon name="paperclip" className="w-3.5 h-3.5" />
              <span>Upload document</span>
            </button>
          )}
          {onNewApproval && (
            <button
              onClick={onNewApproval}
              className={btnPrimary}
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>Add approval</span>
            </button>
          )}
        </div>
      </div>

      {/* Complete Project Header Card */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
          <div className="space-y-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] font-bold text-brand-700 bg-brand-50 px-2 py-0.5 rounded border border-brand-100">
                {projectData.code}
              </span>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-brand-50 text-brand-800 border border-brand-100"
                    title={PROJECT_STAGE_INFO[projectData.status]} data-testid="project-stage-badge">
                {projectData.status}
              </span>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200">
                {projectData.project_type}
              </span>
              {onEditProject && (
                <button type="button" onClick={() => onEditProject(projectData)} data-testid="edit-project"
                        className="text-[11px] font-semibold text-brand-600 hover:text-brand-800">
                  Edit
                </button>
              )}
              {onDeleteProject && (
                <button
                  type="button"
                  disabled={deleting}
                  data-testid="delete-project-profile"
                  onClick={async () => {
                    const name = projectData.name || projectData.code || 'this project';
                    const n = projectData.total_approvals || 0;
                    const ok = window.confirm(
                      `Delete project "${name}"?\n\nThis permanently removes the project` +
                      (n ? ` and its ${n} approval(s)` : '') +
                      ` plus linked documents. This cannot be undone.`
                    );
                    if (!ok) return;
                    setDeleting(true);
                    try {
                      await onDeleteProject(projectData);
                    } finally {
                      setDeleting(false);
                    }
                  }}
                  className="text-[11px] font-semibold text-rose-600 hover:text-rose-800 disabled:opacity-50"
                >
                  {deleting ? 'Deleting…' : 'Delete'}
                </button>
              )}
            </div>
            {PROJECT_STAGE_INFO[projectData.status] && (
              <p className="text-[11px] text-slate-500 max-w-3xl" data-testid="project-stage-meaning">
                <strong className="text-slate-700">{projectData.status}:</strong> {PROJECT_STAGE_INFO[projectData.status]}
              </p>
            )}
            <h1 className="text-xl font-bold text-slate-950 tracking-tight leading-snug">{projectData.name}</h1>
            <p className="text-[13px] font-medium text-slate-700 max-w-3xl leading-snug">{projectData.description}</p>
          </div>

          {/* Compliance Meter */}
          <div className="bg-slate-50 p-4 rounded-xl border border-slate-200 flex-shrink-0 min-w-[200px]">
            <div className={`${fieldLabelClass} mb-1`}>Statutory clearance</div>
            <div className="flex items-baseline gap-2">
              <span className="text-xl font-bold text-slate-950 tracking-tight">{projectData.completion_rate}%</span>
              <span className={`${recordDateMutedClass}`}>{projectData.approved_count}/{projectData.total_approvals}</span>
            </div>
            <div className="w-full bg-slate-200 h-1.5 rounded-full overflow-hidden mt-2">
              <div
                className={`h-full rounded-full transition-all ${
                  projectData.completion_rate >= 80 ? 'bg-emerald-500' : projectData.completion_rate >= 40 ? 'bg-amber-500' : 'bg-rose-500'
                }`}
                style={{ width: `${projectData.completion_rate}%` }}
              ></div>
            </div>
          </div>
        </div>

        {/* Detailed Metadata Grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3 mt-4 pt-4 border-t border-slate-100 text-xs">
          <div>
            <div className={fieldLabelClass}>Location</div>
            <div className="font-semibold text-slate-900 mt-0.5">{projectData.location}</div>
          </div>
          <div>
            <div className={fieldLabelClass}>RERA Registration</div>
            <div className={`${recordDateClass} !text-brand-700 mt-0.5`}>{projectData.rera_number || 'Pending'}</div>
          </div>
          <div>
            <div className={fieldLabelClass}>Project Manager</div>
            <div className="font-semibold text-slate-900 mt-0.5">{projectData.project_manager}</div>
          </div>
          <div>
            <div className={fieldLabelClass}>Start Date</div>
            <div className={`${recordDateClass} mt-0.5`}>{displayDate(projectData.start_date)}</div>
          </div>
          <div>
            <div className={fieldLabelClass}>Est. completion</div>
            <div className={`${recordDateClass} mt-0.5`}>{displayDate(projectData.estimated_completion, 'TBD')}</div>
          </div>
          <div>
            <div className={fieldLabelClass}>Total Built-Up Area</div>
            <div className="font-bold text-slate-900 mt-0.5">{projectData.total_builtup_area || 'N/A'}</div>
          </div>
        </div>
      </div>

      {/* Profile Tabs */}
      <div className="border-b border-slate-200 flex flex-wrap gap-4 text-xs font-semibold">
        <button
          onClick={() => setActiveTab('approvals')}
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'approvals' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="approvals" className="w-3.5 h-3.5" />
          <span>Approvals ({projectData.approvals?.length || 0})</span>
        </button>
        <button
          onClick={() => setActiveTab('documents')}
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'documents' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="documents" className="w-3.5 h-3.5" />
          <span>Documents ({projectData.documents?.length || 0})</span>
        </button>
        <button
          onClick={() => setActiveTab('timeline')}
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'timeline' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="clock" className="w-3.5 h-3.5" />
          <span>Timeline ({projectData.activities?.length || 0})</span>
        </button>
      </div>

      {/* Tab 1: Associated Statutory Approvals */}
      {activeTab === 'approvals' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="cscd-table text-left text-xs">
              <thead>
                <tr className={tableHeaderClass}>
                  <th className={tableThClass}>Authority</th>
                  <th className={tableThClass}>Approval Type</th>
                  <th className={tableThClass}>Status</th>
                  <th className={tableThClass}>Assigned To</th>
                  <th className={tableThClass}>Submission</th>
                  <th className={tableThClass}>Official Deadline</th>
                  <th className={tableThClass}>Validity / Expiry</th>
                  <th className={`${tableThClass} text-right`}>Action</th>
                </tr>
              </thead>
              <tbody className={tableBodyClass}>
                {projectData.approvals?.map(appr => (
                  <tr key={appr.id} className={tableRowClass}>
                    <td className="py-3 px-3 whitespace-nowrap">
                      <AuthorityLabel
                        code={appr.authority_code}
                        name={appr.authority_short_name}
                        size="md"
                      />
                    </td>
                    <td className="py-3 px-3 max-w-xs">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <div className={`${recordTitleClass} truncate`}>{appr.approval_type}</div>
                        {isCustomApproval(appr) && <CustomApprovalBadge />}
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      <StatusBadge status={appr.current_status} />
                    </td>
                    <td className="py-3 px-3 text-slate-800 font-semibold text-[12px]">
                      {appr.assigned_to_name || 'Unassigned'}
                    </td>
                    <td className={`py-3 px-3 ${recordDateClass}`}>{displayDate(appr.submission_date)}</td>
                    <td className="py-3 px-3">
                      {appr.official_deadline ? (
                        <span className={`${recordDateClass} ${appr.official_deadline < appToday && !isClosedStatus(appr.current_status) ? '!text-rose-700' : ''}`}>
                          {displayDate(appr.official_deadline)}
                        </span>
                      ) : <span className={recordDateMutedClass}>—</span>}
                    </td>
                    <td className={`py-3 px-3 ${recordDateClass}`}>
                      {displayDate(appr.validity_expiry_date)}
                      {appr.renewal_required === 1 && (
                        <span className="ml-1 text-[10px] text-brand-700 font-bold" title="Renewal Required">(Renewal)</span>
                      )}
                    </td>
                    <td className="py-3 px-3 text-right">
                      <button
                        onClick={() => onOpenApproval(appr.id)}
                        className={`${btnView} !px-2.5 !py-1`}
                      >
                        View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 2: Project Documents */}
      {activeTab === 'documents' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {projectData.documents?.map(doc => (
              <div key={doc.id} className="p-4 rounded-xl border border-slate-200 hover:border-brand-300 hover:shadow-sm transition flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-1.5 gap-2">
                    <span className="text-[11px] font-semibold text-slate-600 truncate">{doc.category}</span>
                    <VerificationBadge status={doc.verification_status} />
                  </div>
                  <h4 className={`${recordTitleClass} line-clamp-2`}>{doc.title}</h4>
                  <p className={`${recordProjectClass}`}>{doc.document_type}</p>
                </div>
                <div className="mt-3.5 pt-2.5 border-t border-slate-100 flex items-center justify-between">
                  <span className={recordDateMutedClass}>{displayDate(doc.upload_date)}</span>
                  <a
                    href={`/api/documents/${doc.id}/download`}
                    onClick={(e) => { e.preventDefault(); downloadDocument(doc.id, showToast); }}
                    className="text-[11px] font-semibold text-brand-700 hover:text-brand-900"
                    title="Download Original File"
                  >
                    Download
                  </a>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 3: Timeline & Audit History */}
      {activeTab === 'timeline' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4">
          <div className="space-y-3 relative before:absolute before:inset-0 before:left-3 before:w-0.5 before:bg-slate-200">
            {projectData.activities?.map((act, i) => (
              <div key={i} className="relative flex items-start gap-3 pl-6 text-xs">
                <span className="absolute left-1.5 top-1.5 w-3 h-3 rounded-full bg-brand-600 ring-4 ring-white"></span>
                <div className="bg-slate-50 p-3 rounded-lg border border-slate-200 flex-1">
                  <div className="flex items-center justify-between mb-0.5 gap-2">
                    <span className="font-bold text-slate-950">{act.user_name} <span className="font-medium text-slate-600">({act.user_role})</span></span>
                    <span className={`${recordDateMutedClass} !text-[11px] shrink-0`}>{formatStamp(act.created_at)}</span>
                  </div>
                  <div className="text-slate-800 font-medium leading-snug">{act.details}</div>
                  {(act.approval_type || act.approval_code) && (
                    <div className={`${recordProjectClass} mt-1`}>
                      {act.approval_type || act.approval_code}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 8. VIEW COMPONENT: ALL STATUTORY APPROVALS (Core Module)
// ============================================================================
function AllApprovalsView({ approvals, projects, authorities, users, currentUser, onOpenApproval, onNewApproval, onStatusChange, onAssign, globalSearch, onRefresh, initialFilters, onBack }) {
  const [searchTerm, setSearchTerm] = useState(globalSearch || '');
  const [projectFilter, setProjectFilter] = useState(initialFilters?.projectId || 'ALL');
  const [authorityFilter, setAuthorityFilter] = useState(initialFilters?.authorityId || 'ALL');
  const [statusFilter, setStatusFilter] = useState(initialFilters?.status || 'ALL');
  const [priorityFilter, setPriorityFilter] = useState('ALL');
  const [assignedFilter, setAssignedFilter] = useState('ALL');
  const [kindFilter, setKindFilter] = useState('ALL');
  const customCount = useMemo(() => approvals.filter(isCustomApproval).length, [approvals]);
  const [showAdvanced, setShowAdvanced] = useState(
    !!(initialFilters && (initialFilters.projectId && initialFilters.projectId !== 'ALL'
      || initialFilters.authorityId && initialFilters.authorityId !== 'ALL'))
  );

  useEffect(() => {
    if (!initialFilters || !initialFilters.key) return;
    setStatusFilter(initialFilters.status || 'ALL');
    setProjectFilter(initialFilters.projectId || 'ALL');
    setAuthorityFilter(initialFilters.authorityId || 'ALL');
    setPriorityFilter('ALL');
    setAssignedFilter('ALL');
    setShowAdvanced(!!(
      (initialFilters.projectId && initialFilters.projectId !== 'ALL')
      || (initialFilters.authorityId && initialFilters.authorityId !== 'ALL')
    ));
  }, [initialFilters]);

  const assignees = useMemo(() => {
    const map = new Map();
    approvals.forEach(a => {
      if (a.assigned_to_id && a.assigned_to_name) map.set(String(a.assigned_to_id), a.assigned_to_name);
    });
    (users || []).forEach(u => {
      if (CASE_WORKER_ROLES.includes(u.role) && u.active !== 0) {
        map.set(String(u.id), u.name);
      }
    });
    return Array.from(map.entries()).sort((a, b) => a[1].localeCompare(b[1]));
  }, [approvals, users]);

  const advancedActive = [projectFilter, authorityFilter, priorityFilter, assignedFilter]
    .filter(v => v !== 'ALL').length;

  const filtered = useMemo(() => {
    const q = searchTerm.toLowerCase();
    return approvals.filter(a => {
      const matchSearch = searchTerm === '' ||
        a.approval_code.toLowerCase().includes(q) ||
        (a.reference_number && a.reference_number.toLowerCase().includes(q)) ||
        a.approval_type.toLowerCase().includes(q) ||
        a.authority_name.toLowerCase().includes(q) ||
        (a.authority_short_name && a.authority_short_name.toLowerCase().includes(q)) ||
        a.project_name.toLowerCase().includes(q) ||
        (a.assigned_to_name && a.assigned_to_name.toLowerCase().includes(q));

      const matchProject = projectFilter === 'ALL' || String(a.project_id) === projectFilter;
      const matchAuthority = authorityFilter === 'ALL'
        || (authorityFilter === 'CUSTOM' ? a.authority_code === 'CUSTOM' : String(a.authority_id) === authorityFilter);
      const matchStatus = statusFilter === 'ALL' || a.current_status === statusFilter;
      const matchPriority = priorityFilter === 'ALL' || a.priority === priorityFilter;
      const matchAssigned = assignedFilter === 'ALL'
        || (assignedFilter === 'unassigned' && !a.assigned_to_id)
        || String(a.assigned_to_id) === assignedFilter;
      const matchKind = kindFilter === 'ALL'
        || (kindFilter === 'CUSTOM' ? isCustomApproval(a) : !isCustomApproval(a));

      return matchSearch && matchProject && matchAuthority && matchStatus && matchPriority && matchAssigned && matchKind;
    });
  }, [approvals, searchTerm, projectFilter, authorityFilter, statusFilter, priorityFilter, assignedFilter, kindFilter]);

  const clearAdvanced = () => {
    setProjectFilter('ALL');
    setAuthorityFilter('ALL');
    setPriorityFilter('ALL');
    setAssignedFilter('ALL');
  };

  const selectClass = 'w-full bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-brand-600';

  return (
    <div className="space-y-5" data-testid="approvals-management">
      {onBack && (
        <button
          type="button"
          onClick={onBack}
          data-testid="approvals-back-to-overview"
          className="flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 transition"
        >
          <Icon name="chevronRight" className="w-4 h-4 rotate-180" />
          <span>Back to Overview</span>
        </button>
      )}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Approval Management</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            {filtered.length} of {approvals.length} approval{approvals.length === 1 ? '' : 's'}
            {customCount > 0 && <span className="text-violet-700 font-semibold"> · {customCount} custom</span>}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {onNewApproval && (
            <button
              type="button"
              onClick={() => onNewApproval({ custom: true })}
              data-testid="add-custom-approval"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-dashed border-violet-300 bg-violet-50 text-violet-800 hover:bg-violet-100 hover:border-violet-400 transition"
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>Custom approval</span>
            </button>
          )}
          <RefreshButton onClick={onRefresh} />
        </div>
      </div>

      <div className="space-y-2.5">
        <div className="flex flex-col lg:flex-row gap-2.5 lg:items-center">
          <div className="relative flex-1">
            <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search code, type, project, authority..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full bg-white border border-slate-200 rounded-lg pl-9 pr-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-brand-600"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Status"
            className={`${selectClass} lg:w-52`}
          >
            <option value="ALL">All statuses</option>
            {APPROVAL_STATUSES.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <select
            value={kindFilter}
            onChange={(e) => setKindFilter(e.target.value)}
            aria-label="Approval type"
            data-testid="approval-kind-filter"
            className={`${selectClass} lg:w-44`}
          >
            <option value="ALL">All approval types</option>
            <option value="CATALOG">Listed approvals</option>
            <option value="CUSTOM">Custom approvals</option>
          </select>
          <button
            type="button"
            onClick={() => setShowAdvanced(v => !v)}
            data-testid="advanced-filters-toggle"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition whitespace-nowrap ${
              showAdvanced || advancedActive
                ? 'bg-brand-50 text-brand-800 border-brand-200'
                : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
            }`}
          >
            Advanced filters
            {advancedActive > 0 && (
              <span className="min-w-[1.1rem] h-4 px-1 rounded-full bg-brand-600 text-white text-[10px] font-bold flex items-center justify-center">
                {advancedActive}
              </span>
            )}
          </button>
        </div>

        {showAdvanced && (
          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm" data-testid="advanced-filters">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Project</span>
                <select value={projectFilter} onChange={(e) => setProjectFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">All projects</option>
                  {projects.map(p => <option key={p.id} value={String(p.id)}>{p.name}</option>)}
                </select>
              </label>
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Authority</span>
                <select value={authorityFilter} onChange={(e) => setAuthorityFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">All authorities</option>
                  {authorities.map(a => <option key={a.id} value={String(a.id)}>{a.short_name}</option>)}
                  <option value="CUSTOM">Other (custom) authorities</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Priority</span>
                <select value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">All priorities</option>
                  <option value="Critical">Critical</option>
                  <option value="High">High</option>
                  <option value="Medium">Medium</option>
                  <option value="Low">Low</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Assigned to</span>
                <select value={assignedFilter} onChange={(e) => setAssignedFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">Anyone</option>
                  <option value="unassigned">Unassigned</option>
                  {assignees.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                </select>
              </label>
            </div>
            {advancedActive > 0 && (
              <div className="mt-2.5 flex justify-end">
                <button type="button" onClick={clearAdvanced} className="text-[11px] font-semibold text-brand-700 hover:text-brand-900">
                  Clear advanced filters
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto max-h-[70vh]">
          <table className="cscd-table text-left">
            <thead className="sticky top-0 z-10">
              <tr className={tableHeaderClass}>
                <th className={tableThClass}>Authority</th>
                <th className={tableThClass}>Approval</th>
                <th className={tableThClass}>Status</th>
                <th className={tableThClass}>Required docs</th>
                <th className={tableThClass}>Deadline</th>
                <th className={`${tableThClass} text-right`}>Actions</th>
              </tr>
            </thead>
            <tbody className={tableBodyClass}>
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-slate-500" data-testid="approvals-empty">
                    No approvals match your search or filters.
                  </td>
                </tr>
              ) : filtered.map(a => {
                const isOverdue = a.official_deadline && a.official_deadline < appToday && !isClosedStatus(a.current_status);
                const rail = priorityRail(a.priority, { overdue: isOverdue });
                return (
                  <tr
                    key={a.id}
                    className={`${tableRowClass} cursor-pointer ${rail}`}
                    onClick={() => onOpenApproval(a.id)}
                  >
                    <td className="py-3 px-3 align-top whitespace-nowrap">
                      <AuthorityLabel
                        code={a.authority_code}
                        name={a.authority_short_name || a.authority_name}
                        size="lg"
                      />
                    </td>
                    <td className="py-3 px-3 align-top min-w-[12rem]">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <div className={`${recordTitleClass} line-clamp-1`}>{a.approval_type}</div>
                        {isCustomApproval(a) && <CustomApprovalBadge />}
                      </div>
                      <div className={recordProjectClass}>{a.project_name}</div>
                    </td>
                    <td className="py-3 px-3 align-top whitespace-nowrap">
                      <StatusBadge status={a.current_status} />
                    </td>
                    <td className="py-3 px-3 align-top whitespace-nowrap">
                      {a.checklist_total ? (
                        <ChecklistProgress compact summary={checklistSummaryOf(a)} />
                      ) : (
                        <span className="text-slate-400 font-semibold">—</span>
                      )}
                    </td>
                    <td className="py-3 px-3 align-top whitespace-nowrap">
                      {a.official_deadline ? (
                        <span className={`${recordDateClass} ${isOverdue ? '!text-rose-700' : ''}`}>
                          {displayDate(a.official_deadline)}
                        </span>
                      ) : (
                        <span className="text-slate-500 font-semibold">—</span>
                      )}
                    </td>
                    <td className="py-3 px-3 align-top text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center justify-end gap-1.5">
                        {canModifyApproval(currentUser, a) && (
                          <button
                            onClick={() => onStatusChange(a)}
                            className={`${btnStatus} !px-2.5 !py-1`}
                            title={isPrivilegedRole(currentUser)
                              ? 'Update workflow status'
                              : 'Update workflow status (assigned to you)'}
                            data-testid="approval-status-action"
                          >
                            Status
                          </button>
                        )}
                        <button
                          onClick={() => onOpenApproval(a.id)}
                          className={`${btnView} !px-2.5 !py-1`}
                        >
                          View
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 9. VIEW COMPONENT: MY ASSIGNED APPROVALS
// ============================================================================
/** Column grid shared by every My Approvals row so authority / clearance / dates / status / actions line up. */
const MY_APPROVAL_GRID = 'md:grid md:grid-cols-[3rem_minmax(0,1fr)_9rem_10.5rem_9rem] md:items-center md:gap-x-4';

function MyApprovalsColumnHeader({ showUpdate }) {
  const label = 'text-[10px] font-bold uppercase tracking-[0.08em] text-slate-500';
  return (
    <div className={`hidden ${MY_APPROVAL_GRID} px-4 py-2 bg-slate-50/80 border-b border-slate-200`} aria-hidden="true">
      <span className={label}>Authority</span>
      <span className={label}>Clearance</span>
      <span className={label}>Dates</span>
      <span className={label}>Status</span>
      <span className={`${label} text-right`}>{showUpdate ? 'Actions' : 'Open'}</span>
    </div>
  );
}

function MyApprovalRow({ a, rail, showUpdate = false, showRemarks = false, showDates = true, onOpenApproval, onStatusChange }) {
  const remarks = (a.remarks || '').trim();
  return (
    <div className={`px-4 py-4 flex flex-col gap-3 ${MY_APPROVAL_GRID} hover:bg-slate-50/70 transition ${rail || ''}`}>
      {/* Authority mark */}
      <div className="hidden md:flex items-center justify-center">
        <AuthorityLabel code={a.authority_code} name={a.authority_short_name} size="xs" className="shrink-0" />
      </div>

      {/* Clearance: title → project → remarks */}
      <div className="min-w-0 flex items-start gap-3">
        <div className="md:hidden shrink-0">
          <AuthorityLabel code={a.authority_code} name={a.authority_short_name} size="xs" className="shrink-0" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 min-w-0">
            <div className={`${recordTitleClass} truncate`} title={a.approval_type}>{a.approval_type}</div>
            {isCustomApproval(a) && <CustomApprovalBadge />}
          </div>
          <div className="mt-1 flex items-center gap-1.5 min-w-0 text-[12px] text-slate-600">
            <Icon name="projects" className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <span className="truncate font-medium" title={a.project_name}>{a.project_name}</span>
          </div>
          {showRemarks && remarks && (
            <div className="mt-1 text-[12px] text-slate-500 line-clamp-1" title={remarks}>{remarks}</div>
          )}
        </div>
      </div>

      {/* Dates */}
      <div className="min-w-0">
        {showDates ? (
          <dl className="space-y-0.5">
            <div className="flex items-baseline gap-2">
              <dt className="w-[3.1rem] shrink-0 text-[10px] font-bold uppercase tracking-wide text-slate-400">Filed</dt>
              <dd className={`${recordDateMutedClass} !text-[11.5px]`}>{displayDate(a.submission_date, '—')}</dd>
            </div>
            <div className="flex items-baseline gap-2">
              <dt className="w-[3.1rem] shrink-0 text-[10px] font-bold uppercase tracking-wide text-slate-400">Due</dt>
              <dd className={`${recordDateClass} !text-[11.5px]`}>{displayDate(a.official_deadline, '—')}</dd>
            </div>
          </dl>
        ) : (
          <span className="hidden md:inline text-slate-300">—</span>
        )}
      </div>

      {/* Status + priority */}
      <div className="flex flex-wrap md:flex-col md:items-start items-center gap-1.5">
        <StatusBadge status={a.current_status} />
        {a.priority && (
          <PriorityBadge priority={a.priority} auto={!!a.priority_reason} reason={a.priority_reason} expedited={!!a.expedited} manual={!!a.priority_manual} />
        )}
      </div>

      {/* Actions */}
      <div className="flex items-center gap-2 md:justify-end">
        {showUpdate && (
          <button type="button" onClick={() => onStatusChange(a)} className={`${btnStatus} !px-3 !py-1.5`}>
            Update
          </button>
        )}
        <button type="button" onClick={() => onOpenApproval(a.id)} className={`${btnView} !px-3 !py-1.5`}>
          View
        </button>
      </div>
    </div>
  );
}

function MyApprovalsSection({ innerRef, testId, tone, title, hint, count, icon, emptyText, showUpdate, children }) {
  const tones = {
    orange: { wrap: 'border-orange-200/90', head: 'bg-orange-50/60 border-orange-100', title: 'text-orange-900', pill: 'bg-orange-100 text-orange-800', icon: 'text-orange-600' },
    blue: { wrap: 'border-slate-200', head: 'bg-sky-50/50 border-sky-100', title: 'text-slate-900', pill: 'bg-sky-100 text-sky-800', icon: 'text-sky-600' },
    green: { wrap: 'border-slate-200', head: 'bg-emerald-50/50 border-emerald-100', title: 'text-emerald-900', pill: 'bg-emerald-100 text-emerald-800', icon: 'text-emerald-600' },
  }[tone] || {};
  return (
    <section ref={innerRef} className={`bg-white rounded-2xl border shadow-sm overflow-hidden ${tones.wrap}`} data-testid={testId}>
      <header className={`px-4 py-3 border-b flex items-center justify-between gap-3 ${tones.head}`}>
        <div className="flex items-center gap-2.5 min-w-0">
          {icon && <Icon name={icon} className={`w-4 h-4 shrink-0 ${tones.icon}`} />}
          <h2 className={`text-sm font-bold tracking-tight ${tones.title}`}>{title}</h2>
          <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full tabular-nums ${tones.pill}`}>{count}</span>
        </div>
        {hint && <p className="hidden sm:block text-[11px] text-slate-500 truncate">{hint}</p>}
      </header>
      {count === 0 ? (
        <div className="px-4 py-10 text-center text-xs text-slate-500">{emptyText}</div>
      ) : (
        <>
          <MyApprovalsColumnHeader showUpdate={showUpdate} />
          <div className="divide-y divide-slate-100">{children}</div>
        </>
      )}
    </section>
  );
}


function MyApprovalsView({ approvals, currentUser, onOpenApproval, onStatusChange, onRefresh }) {
  const urgentActions = approvals.filter(a => ['Clarification Required', 'Draft', 'Documents Pending'].includes(a.current_status));
  const inProgress = approvals.filter(a => ['Ready for Submission', 'Submitted', 'Under Review'].includes(a.current_status));
  const completed = approvals.filter(a => isClosedStatus(a.current_status));
  const [bucket, setBucket] = useState('all'); // all | action | progress | closed
  const actionRef = useRef(null);
  const progressRef = useRef(null);
  const closedRef = useRef(null);

  const selectBucket = (next) => {
    setBucket(next);
    const ref = next === 'action' ? actionRef : next === 'progress' ? progressRef : next === 'closed' ? closedRef : null;
    requestAnimationFrame(() => {
      if (ref && ref.current) ref.current.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  };

  const showAction = bucket === 'all' || bucket === 'action';
  const showProgress = bucket === 'all' || bucket === 'progress';
  const showClosed = bucket === 'all' || bucket === 'closed';

  const kpiClass = (active, tone) => {
    const base = 'text-left w-full p-4 rounded-xl border shadow-sm transition focus:outline-none focus:ring-2 focus:ring-offset-1';
    if (tone === 'orange') {
      return `${base} ${active ? 'border-orange-400 ring-2 ring-orange-200 bg-orange-50' : 'border-orange-200 bg-orange-50/30 hover:border-orange-300 hover:bg-orange-50'} focus:ring-orange-300`;
    }
    if (tone === 'blue') {
      return `${base} ${active ? 'border-blue-400 ring-2 ring-blue-200 bg-blue-50' : 'border-blue-200 bg-blue-50/30 hover:border-blue-300 hover:bg-blue-50'} focus:ring-blue-300`;
    }
    return `${base} ${active ? 'border-emerald-400 ring-2 ring-emerald-200 bg-emerald-50' : 'border-emerald-200 bg-emerald-50/30 hover:border-emerald-300 hover:bg-emerald-50'} focus:ring-emerald-300`;
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">My Assigned Statutory Clearances</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Workload queue for <strong>{currentUser.name}</strong> ({currentUser.role})
          </p>
        </div>
        <div className="flex items-center gap-2">
          {bucket !== 'all' && (
            <button
              type="button"
              onClick={() => setBucket('all')}
              className="text-xs font-semibold text-slate-600 hover:text-slate-900 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white"
              data-testid="my-approvals-clear-filter"
            >
              Show all
            </button>
          )}
          <RefreshButton onClick={onRefresh} />
        </div>
      </div>

      {/* Summary KPI Mini Cards — click to open that queue */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <button
          type="button"
          onClick={() => selectBucket('action')}
          className={kpiClass(bucket === 'action', 'orange')}
          data-testid="my-approvals-kpi-action"
        >
          <div className="text-[10px] font-semibold uppercase tracking-wide text-orange-800">Action required</div>
          <div className="text-xl font-bold text-orange-700 tracking-tight mt-1">{urgentActions.length}</div>
          <div className="text-xs text-slate-500 mt-1">Draft, Documents Pending or Clarification Required</div>
          <div className="text-[10px] font-semibold text-orange-700 mt-2">View queue →</div>
        </button>
        <button
          type="button"
          onClick={() => selectBucket('progress')}
          className={kpiClass(bucket === 'progress', 'blue')}
          data-testid="my-approvals-kpi-progress"
        >
          <div className="text-[10px] font-semibold uppercase tracking-wide text-blue-800">In progress</div>
          <div className="text-xl font-bold text-blue-700 tracking-tight mt-1">{inProgress.length}</div>
          <div className="text-xs text-slate-500 mt-1">Ready for Submission, Submitted or Under Review</div>
          <div className="text-[10px] font-semibold text-blue-700 mt-2">View queue →</div>
        </button>
        <button
          type="button"
          onClick={() => selectBucket('closed')}
          className={kpiClass(bucket === 'closed', 'green')}
          data-testid="my-approvals-kpi-closed"
        >
          <div className="text-[10px] font-semibold uppercase tracking-wide text-emerald-800">Closed</div>
          <div className="text-xl font-bold text-emerald-700 tracking-tight mt-1">{completed.length}</div>
          <div className="text-xs text-slate-500 mt-1">Approved, Rejected or Expired</div>
          <div className="text-[10px] font-semibold text-emerald-700 mt-2">View queue →</div>
        </button>
      </div>

      {/* Action Required Queue */}
      {showAction && (
        <MyApprovalsSection
          innerRef={actionRef}
          testId="my-approvals-section-action"
          tone="orange"
          icon="alertTriangle"
          title="Priority clearance tasks"
          hint="Needs your action"
          count={urgentActions.length}
          emptyText="No urgent clearance tasks awaiting your action."
          showUpdate
        >
          {urgentActions.map(a => (
            <MyApprovalRow
              key={a.id}
              a={a}
              rail={a.current_status === 'Clarification Required' ? TONE_RAIL.attention : priorityRail(a.priority) || TONE_RAIL.watch}
              showUpdate
              showRemarks
              onOpenApproval={onOpenApproval}
              onStatusChange={onStatusChange}
            />
          ))}
        </MyApprovalsSection>
      )}

      {/* In Progress Queue */}
      {showProgress && (
        <MyApprovalsSection
          innerRef={progressRef}
          testId="my-approvals-section-progress"
          tone="blue"
          icon="clock"
          title="In progress"
          hint="Filed or ready to file"
          count={inProgress.length}
          emptyText="No approvals currently in progress."
        >
          {inProgress.map(a => (
            <MyApprovalRow
              key={a.id}
              a={a}
              rail={TONE_RAIL.flow}
              onOpenApproval={onOpenApproval}
              onStatusChange={onStatusChange}
            />
          ))}
        </MyApprovalsSection>
      )}

      {/* Closed Queue */}
      {showClosed && (
        <MyApprovalsSection
          innerRef={closedRef}
          testId="my-approvals-section-closed"
          tone="green"
          icon="checkCircle"
          title="Closed"
          hint="Approved, rejected or expired"
          count={completed.length}
          emptyText="No closed approvals yet."
        >
          {completed.map(a => (
            <MyApprovalRow
              key={a.id}
              a={a}
              rail={a.current_status === 'Expired' ? TONE_RAIL.critical : TONE_RAIL.done}
              onOpenApproval={onOpenApproval}
              onStatusChange={onStatusChange}
            />
          ))}
        </MyApprovalsSection>
      )}
    </div>
  );
}

// ============================================================================
// 10. VIEW COMPONENT: CENTRALIZED DOCUMENT REPOSITORY (Meon RERA Inspired)
// ============================================================================
function VerificationBadge({ status }) {
  const map = {
    Verified: 'bg-emerald-100 text-emerald-900 ring-emerald-400',
    Rejected: 'bg-rose-100 text-rose-900 ring-rose-400',
    Pending: 'bg-amber-100 text-amber-950 ring-amber-400',
  };
  return (
    <span
      className={`inline-flex items-center justify-center min-w-[6.75rem] h-8 px-3 rounded-md text-[13px] font-bold tracking-tight ring-1 ring-inset whitespace-nowrap ${map[status] || map.Pending}`}
      title={status || 'Pending'}
    >
      {status || 'Pending'}
    </span>
  );
}

function DocumentRepositoryView({ documents, projects, authorities, approvals, currentUser, onUploadDoc, onPreviewDoc, onRefresh, onDocumentChanged, globalSearch, showToast }) {
  const [searchTerm, setSearchTerm] = useState(globalSearch || '');
  const [projectFilter, setProjectFilter] = useState('ALL');
  const [categoryFilter, setCategoryFilter] = useState('ALL');
  const [authorityFilter, setAuthorityFilter] = useState('ALL');
  const [verificationFilter, setVerificationFilter] = useState('ALL');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [verifyPrompt, setVerifyPrompt] = useState(null); // { doc, intent }

  const categories = [
    'Application Forms',
    'Building Plans',
    'NOCs',
    'Registration Certificates',
    'Approval Letters',
    'Supporting Documents',
    'Renewal Documents'
  ];

  const advancedActive = [categoryFilter, authorityFilter, verificationFilter]
    .filter(v => v !== 'ALL').length;

  const filtered = useMemo(() => {
    const q = searchTerm.toLowerCase();
    return documents.filter(d => {
      const matchSearch = searchTerm === '' ||
        (d.title || '').toLowerCase().includes(q) ||
        (d.document_code || '').toLowerCase().includes(q) ||
        (d.project_name || '').toLowerCase().includes(q) ||
        (d.uploaded_by || '').toLowerCase().includes(q) ||
        (d.authority_name || '').toLowerCase().includes(q) ||
        (d.approval_code || '').toLowerCase().includes(q);

      const matchProject = projectFilter === 'ALL' || String(d.project_id) === projectFilter;
      const matchCategory = categoryFilter === 'ALL' || d.category === categoryFilter;
      const matchAuthority = authorityFilter === 'ALL' || d.authority_name === authorityFilter;
      const matchVerif = verificationFilter === 'ALL' || d.verification_status === verificationFilter;

      return matchSearch && matchProject && matchCategory && matchAuthority && matchVerif;
    });
  }, [documents, searchTerm, projectFilter, categoryFilter, authorityFilter, verificationFilter]);

  // Documents with a verification request in flight; ignores repeat clicks on the same document.
  const verifyInFlight = useRef(new Set());
  const [verifyBusy, setVerifyBusy] = useState(false);

  const confirmVerify = async (remarks) => {
    if (!verifyPrompt) return;
    const { doc, intent } = verifyPrompt;
    if (verifyInFlight.current.has(doc.id)) return;
    verifyInFlight.current.add(doc.id);
    setVerifyBusy(true);
    try {
      const res = await fetch(`/api/documents/${doc.id}/verify`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          verification_status: intent,
          verification_remarks: remarks || (
            intent === 'Verified' ? `Verified by ${currentUser.name}` : ''
          ),
        })
      });
      if (res.ok) {
        const body = await res.json().catch(() => ({}));
        showToast(body.message || (intent === 'Pending' ? 'Verification undone' : `Document marked as ${intent}`));
        setVerifyPrompt(null);
        onDocumentChanged();
      } else {
        showToast(await errorMessage(res, 'Failed to update document verification'), 'error');
      }
    } catch (e) {
      console.error(e);
      showToast('Error updating document verification', 'error');
    } finally {
      verifyInFlight.current.delete(doc.id);
      setVerifyBusy(false);
    }
  };

  const clearAdvanced = () => {
    setCategoryFilter('ALL');
    setAuthorityFilter('ALL');
    setVerificationFilter('ALL');
  };

  const selectClass = 'w-full bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-brand-600';

  return (
    <div className="space-y-5" data-testid="document-repository">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Document Repository</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            {filtered.length} of {documents.length} document{documents.length === 1 ? '' : 's'}
          </p>
        </div>
        <RefreshButton onClick={onRefresh} />
      </div>

      <div className="space-y-2.5">
        <div className="flex flex-col lg:flex-row gap-2.5 lg:items-center">
          <div className="relative flex-1">
            <Icon name="search" className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search title, code, project, authority..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full bg-white border border-slate-200 rounded-lg pl-9 pr-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-brand-600"
            />
          </div>
          <select
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            aria-label="Project"
            className={`${selectClass} lg:w-56`}
          >
            <option value="ALL">All projects</option>
            {projects.map(p => (
              <option key={p.id} value={String(p.id)}>{p.name}</option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setShowAdvanced(v => !v)}
            data-testid="doc-advanced-filters-toggle"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition whitespace-nowrap ${
              showAdvanced || advancedActive
                ? 'bg-brand-50 text-brand-800 border-brand-200'
                : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
            }`}
          >
            Advanced filters
            {advancedActive > 0 && (
              <span className="min-w-[1.1rem] h-4 px-1 rounded-full bg-brand-600 text-white text-[10px] font-bold flex items-center justify-center">
                {advancedActive}
              </span>
            )}
          </button>
        </div>

        {showAdvanced && (
          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm" data-testid="doc-advanced-filters">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Category</span>
                <select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">All categories</option>
                  {categories.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Authority</span>
                <select value={authorityFilter} onChange={(e) => setAuthorityFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">All authorities</option>
                  {authorities.map(a => <option key={a.id} value={a.short_name}>{a.short_name}</option>)}
                </select>
              </label>
              <label className="space-y-1">
                <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">Verification</span>
                <select value={verificationFilter} onChange={(e) => setVerificationFilter(e.target.value)} className={selectClass}>
                  <option value="ALL">All statuses</option>
                  <option value="Verified">Verified</option>
                  <option value="Pending">Pending</option>
                  <option value="Rejected">Rejected</option>
                </select>
              </label>
            </div>
            {advancedActive > 0 && (
              <div className="mt-2.5 flex justify-end">
                <button type="button" onClick={clearAdvanced} className="text-[11px] font-semibold text-brand-700 hover:text-brand-900">
                  Clear advanced filters
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <div className="overflow-x-auto max-h-[70vh]">
          <table className="cscd-table text-left table-fixed min-w-[44rem]">
            <colgroup>
              <col className="w-[8rem]" />
              <col className="w-[28%]" />
              <col className="w-[12rem]" />
              <col className="w-[9rem]" />
              <col className="w-[8rem]" />
              <col className="w-[6rem]" />
              <col className="w-[14rem]" />
            </colgroup>
            <thead className="sticky top-0 z-10">
              <tr className={tableHeaderClass}>
                <th className={tableThClass}>Authority</th>
                <th className={tableThClass}>Document</th>
                <th className={tableThClass}>Project</th>
                <th className={tableThClass}>Category</th>
                <th className={tableThClass}>Date</th>
                <th className={tableThClass}>Status</th>
                <th className={`${tableThClass} text-right`}>Actions</th>
              </tr>
            </thead>
            <tbody className={tableBodyClass}>
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-slate-500" data-testid="documents-empty">
                    No documents match your search or filters.
                  </td>
                </tr>
              ) : filtered.map(doc => (
                <tr key={doc.id} className={tableRowClass}>
                  <td className="py-3 px-3 align-middle whitespace-nowrap">
                    {doc.authority_name ? (
                      <AuthorityLabel code={doc.authority_code} name={doc.authority_name} size="md" />
                    ) : (
                      <span className="text-[12px] font-semibold text-slate-600">General</span>
                    )}
                  </td>
                  <td className="py-3 px-3 align-middle min-w-0">
                    <div className={`${recordTitleClass} truncate`} title={doc.title}>{doc.title}</div>
                    {doc.approval_type && (
                      <div className={`${recordProjectClass} !mt-0.5`} title={doc.approval_type}>
                        Linked: {doc.approval_type}
                      </div>
                    )}
                    {doc.file_available === false && (
                      <div
                        data-testid="file-missing"
                        className="text-[10px] text-rose-600 font-semibold"
                        title="The file for this record is not on the server, so it cannot be previewed or downloaded."
                      >
                        File unavailable
                      </div>
                    )}
                  </td>
                  <td className="py-3 px-3 align-middle min-w-0">
                    <div className={`${recordProjectClass} !mt-0 !text-[12px]`} title={doc.project_name}>{doc.project_name}</div>
                  </td>
                  <td className="py-3 px-3 align-middle min-w-0">
                    <span className="block text-[12px] font-semibold text-slate-800 truncate" title={doc.category}>{doc.category}</span>
                  </td>
                  <td className="py-3 px-3 align-middle min-w-0">
                    <div className={recordDateClass}>{displayDate(doc.upload_date)}</div>
                  </td>
                  <td className="py-3 px-3 align-middle whitespace-nowrap">
                    <VerificationBadge status={doc.verification_status} />
                  </td>
                  <td className="py-3 px-3 align-middle text-right whitespace-nowrap">
                    <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                      <button
                        type="button"
                        onClick={() => onPreviewDoc(doc.id)}
                        disabled={doc.file_available === false}
                        className={`${btnView} ${btnCompact}`}
                        title="Preview"
                      >
                        Preview
                      </button>
                      <button
                        type="button"
                        onClick={() => { if (doc.file_available !== false) downloadDocument(doc.id, showToast); }}
                        disabled={doc.file_available === false}
                        className={`${btnSecondary} ${btnCompact}`}
                        title="Download"
                      >
                        Download
                      </button>
                      {isPrivilegedRole(currentUser) && doc.verification_status === 'Pending' && (
                        <button
                          type="button"
                          onClick={() => setVerifyPrompt({ doc, intent: 'Verified' })}
                          className={`${btnSuccess} ${btnCompact}`}
                          title="Verify document"
                        >
                          Verify
                        </button>
                      )}
                      {isPrivilegedRole(currentUser) && (doc.verification_status === 'Verified' || doc.verification_status === 'Rejected') && (
                        <button
                          type="button"
                          onClick={() => setVerifyPrompt({ doc, intent: 'Pending' })}
                          className={`${btnGhost} ${btnCompact}`}
                          title="Undo verification"
                          data-testid="doc-undo-verify"
                        >
                          Undo
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {verifyPrompt && (
        <DocumentVerifyConfirmModal
          doc={verifyPrompt.doc}
          intent={verifyPrompt.intent}
          busy={verifyBusy}
          onClose={() => !verifyBusy && setVerifyPrompt(null)}
          onConfirm={confirmVerify}
        />
      )}
    </div>
  );
}

// ============================================================================
// 11. VIEW COMPONENT: DEADLINES & RENEWALS (Section 6 Requirement)
// ============================================================================
function DeadlinesView({ deadlines, onOpenApproval, onAddVerifiedDeadline, onRefresh, currentUser, onExpedite, onRenewal, onWorkflowChanged, syncVersion, showToast }) {
  const [activeTab, setActiveTab] = useState('overdue');
  const [renewalBucket, setRenewalBucket] = useState('overdue');

  if (!deadlines) return <div className="p-8 text-center text-slate-500">Loading deadlines...</div>;

  const summary = deadlines.summary || {};
  // The thresholds come from the server, so the card wording always matches the rule it applies.
  const followupDays = deadlines.followup_days || 25;
  const renewalDays = deadlines.renewal_window_days || 90;
  const renewalSoonDays = deadlines.renewal_due_soon_days || 30;
  const tracker = deadlines.renewal_tracker || {};
  const canRecordDates = isPrivilegedRole(currentUser);
  const linkBtn = 'text-[11px] font-semibold text-slate-700 hover:text-slate-950 underline-offset-2 hover:underline';

  const cards = [
    {
      id: 'overdue',
      label: 'Submission Delayed',
      count: summary.total_overdue,
      tone: 'text-rose-800',
      active: 'border-rose-300 bg-rose-50/70 tone-card-critical',
      idle: 'tone-card-critical',
      help: 'Unfiled applications (Draft / Documents Pending / Ready) whose official submission deadline is before today. Once submitted, cases leave this list — even if still Under Review or not Approved.',
    },
    {
      id: 'upcoming',
      label: 'Submission Due Soon',
      count: summary.total_upcoming,
      tone: 'text-blue-700',
      active: 'border-blue-300 bg-blue-50/60 tone-card-flow',
      idle: 'tone-card-flow',
      help: 'Unfiled applications with an official submission deadline in the next 30 days.',
    },
    {
      id: 'followup',
      label: `Follow-up (${followupDays}+d)`,
      count: summary.total_followup_needed,
      tone: 'text-amber-800',
      active: 'border-amber-300 bg-amber-50/60 tone-card-watch',
      idle: 'tone-card-watch',
      help: `Already filed (Submitted / Under Review / Clarification) and with the authority for ${followupDays}+ days.`,
    },
    {
      id: 'renewals',
      label: 'Renewal Tracker',
      count: summary.total_renewals_due,
      tone: 'text-orange-800',
      active: 'border-orange-300 bg-orange-50/70 tone-card-attention',
      idle: 'tone-card-attention',
      help: `Approved certificates and Expired ones only. Buckets: Renewal Overdue, Due Soon (≤${renewalSoonDays}d), Upcoming (≤${renewalDays}d), Expired Certificates. Renewal dates are collected when status moves to Approved.`,
    },
  ];
  const activeHelp = (cards.find(c => c.id === activeTab) || cards[0]).help;
  const renewalBuckets = [
    { id: 'overdue', label: 'Renewal Overdue', items: tracker.overdue || [], tone: 'text-rose-800' },
    { id: 'due_soon', label: 'Renewal Due Soon', items: tracker.due_soon || [], tone: 'text-orange-800' },
    { id: 'upcoming', label: 'Upcoming Renewals', items: tracker.upcoming || [], tone: 'text-slate-800' },
    { id: 'expired', label: 'Expired Certificates', items: tracker.expired || [], tone: 'text-stone-700' },
  ];
  const activeRenewalBucket = renewalBuckets.find(b => b.id === renewalBucket) || renewalBuckets[0];

  return (
    <div className="space-y-5" data-testid="deadlines-view">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Deadlines &amp; Renewals</h1>
          <p className="text-xs text-slate-500 mt-0.5">Submission delays are separate from certificate renewal tracking</p>
        </div>
        <div className="flex items-center gap-2">
          <RefreshButton onClick={onRefresh} />
          {canRecordDates && (
            <button
              onClick={onAddVerifiedDeadline}
              className={btnPrimary}
            >
              <Icon name="plus" className="w-3.5 h-3.5" />
              <span>Record verified date</span>
            </button>
          )}
        </div>
      </div>

      <PendingExpediteQueue
        currentUser={currentUser}
        syncVersion={syncVersion}
        onChanged={onWorkflowChanged}
        onOpenApproval={onOpenApproval}
        showToast={showToast}
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {cards.map(item => (
          <button
            key={item.id}
            type="button"
            onClick={() => setActiveTab(item.id)}
            title={item.help}
            className={`text-left p-4 rounded-xl border transition ${item.idle} ${
              activeTab === item.id
                ? `${item.active} shadow-sm`
                : 'bg-white border-slate-200 hover:border-slate-300 hover:shadow-sm'
            }`}
          >
            <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{item.label}</div>
            <div className={`text-xl font-bold tracking-tight mt-1 ${item.tone}`}>{item.count ?? 0}</div>
          </button>
        ))}
      </div>

      <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-[11px] text-slate-600 leading-relaxed" data-testid="deadlines-help">
        <span className="font-semibold text-slate-800">What this tab shows: </span>
        {activeHelp}
      </div>

      {activeTab === 'overdue' && (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 text-[12px] font-bold text-slate-800 uppercase tracking-wide">
            Submission Delayed · {(deadlines.overdue_applications || []).length}
          </div>
          <div className="divide-y divide-slate-100">
            {(deadlines.overdue_applications || []).length === 0 ? (
              <div className="px-4 py-8 text-center text-xs text-slate-500">No submission-delayed applications.</div>
            ) : (
              deadlines.overdue_applications.map(item => (
                <div
                  key={item.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => onOpenApproval(item.id)}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenApproval(item.id); } }}
                  className={`px-4 py-3.5 hover:brightness-[0.98] cursor-pointer flex items-center justify-between gap-3 ${TONE_RAIL.critical}`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className={`${recordTitleClass} truncate`}>{item.approval_type}</span>
                      <AuthorityLabel code={item.authority_code} name={item.authority_short_name} size="md" className="shrink-0" />
                    </div>
                    <div className={`${recordProjectClass} truncate`}>
                      {item.project_name}
                      {item.assigned_to_name ? ` · ${item.assigned_to_name}` : ''}
                      {item.expedite_pending ? ' · Expedite pending' : ''}
                      {item.expedited ? ' · Expedited' : ''}
                    </div>
                  </div>
                  <div className="text-right shrink-0 space-y-0.5">
                    <div className="text-[11px] font-bold text-rose-800 font-mono">{item.days_overdue}d late to file</div>
                    <div className={recordDateClass}>
                      {displayDate(item.official_deadline)}<VerifiedTag info={(item.date_verification || {}).official_deadline} />
                    </div>
                    {canModifyApproval(currentUser, item) && !item.expedited && !item.expedite_pending && (
                      <button
                        type="button"
                        onClick={(e) => { e.stopPropagation(); onExpedite(item); }}
                        className={linkBtn}
                      >
                        {isPrivilegedRole(currentUser) ? 'Expedite' : 'Request expedite'}
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {activeTab === 'upcoming' && (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 text-[12px] font-bold text-slate-800 uppercase tracking-wide">
            Submission Due Soon · {(deadlines.upcoming_deadlines || []).length}
          </div>
          <div className="divide-y divide-slate-100">
            {(deadlines.upcoming_deadlines || []).length === 0 ? (
              <div className="px-4 py-8 text-center text-xs text-slate-500">No unfiled applications due in the next 30 days.</div>
            ) : deadlines.upcoming_deadlines.map(item => (
              <div
                key={item.id}
                role="button"
                tabIndex={0}
                onClick={() => onOpenApproval(item.id)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenApproval(item.id); } }}
                className={`px-4 py-3.5 hover:brightness-[0.98] cursor-pointer flex items-center justify-between gap-3 ${daysRail(item.days_remaining)}`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className={`${recordTitleClass} truncate`}>{item.approval_type}</span>
                    <AuthorityLabel code={item.authority_code} name={item.authority_short_name} size="md" className="shrink-0" />
                  </div>
                  <div className={`${recordProjectClass} truncate`}>
                    {item.project_name}{item.assigned_to_name ? ` · ${item.assigned_to_name}` : ''}
                  </div>
                </div>
                <div className="text-right shrink-0 space-y-0.5">
                  <div className={`text-[11px] font-bold font-mono ${
                    item.days_remaining <= 7 ? 'text-rose-700' : item.days_remaining <= 15 ? 'text-amber-800' : 'text-blue-700'
                  }`}>
                    {item.days_remaining}d left
                  </div>
                  <div className={recordDateClass}>
                    {displayDate(item.official_deadline)}<VerifiedTag info={(item.date_verification || {}).official_deadline} />
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === 'followup' && (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 text-[12px] font-bold text-slate-800 uppercase tracking-wide">
            Awaiting follow-up · {(deadlines.awaiting_followup || []).length}
          </div>
          <div className="divide-y divide-slate-100">
            {(deadlines.awaiting_followup || []).length === 0 ? (
              <div className="px-4 py-8 text-center text-xs text-slate-500">No filings have been with the authority for {followupDays}+ days.</div>
            ) : deadlines.awaiting_followup.map(item => (
              <div
                key={item.id}
                role="button"
                tabIndex={0}
                onClick={() => onOpenApproval(item.id)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenApproval(item.id); } }}
                className={`px-4 py-3.5 hover:brightness-[0.98] cursor-pointer flex items-center justify-between gap-3 ${item.days_pending_with_authority >= 40 ? TONE_RAIL.attention : TONE_RAIL.watch}`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className={`${recordTitleClass} truncate`}>{item.approval_type}</span>
                    <AuthorityLabel code={item.authority_code} name={item.authority_short_name} size="md" className="shrink-0" />
                  </div>
                  <div className={`${recordProjectClass} truncate`}>
                    {item.project_name}
                  </div>
                </div>
                <div className="text-right shrink-0 space-y-0.5">
                  <div className={`text-[11px] font-bold font-mono ${item.days_pending_with_authority >= 40 ? 'text-orange-800' : 'text-amber-800'}`}>{item.days_pending_with_authority}d pending</div>
                  <div className={recordDateClass}>Submitted {displayDate(item.submission_date)}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === 'renewals' && (
        <div className="space-y-3" data-testid="renewal-tracker">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-2">
            {renewalBuckets.map((bucket) => (
              <button
                key={bucket.id}
                type="button"
                onClick={() => setRenewalBucket(bucket.id)}
                className={`text-left p-3 rounded-xl border transition ${
                  renewalBucket === bucket.id
                    ? 'border-orange-300 bg-orange-50 shadow-sm'
                    : 'border-slate-200 bg-white hover:border-slate-300'
                }`}
              >
                <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{bucket.label}</div>
                <div className={`text-lg font-bold mt-0.5 ${bucket.tone}`}>{bucket.items.length}</div>
              </button>
            ))}
          </div>
          <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 text-[12px] font-bold text-slate-800 uppercase tracking-wide">
              {activeRenewalBucket.label} · {activeRenewalBucket.items.length}
            </div>
            <div className="divide-y divide-slate-100">
              {activeRenewalBucket.items.length === 0 ? (
                <div className="px-4 py-8 text-center text-xs text-slate-500">Nothing in this renewal category.</div>
              ) : activeRenewalBucket.items.map(item => (
                <div
                  key={item.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => onOpenApproval(item.id)}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenApproval(item.id); } }}
                  className={`px-4 py-3.5 hover:brightness-[0.98] cursor-pointer flex items-center justify-between gap-3 ${
                    item.current_status === 'Expired' || item.days_to_expiry < 0 ? TONE_RAIL.critical : daysRail(item.days_to_expiry)
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className={`${recordTitleClass} truncate`}>{item.approval_type}</span>
                      <StatusBadge status={item.current_status} />
                    </div>
                    <div className={`${recordProjectClass} truncate`}>
                      {item.project_name}
                      {' · '}
                      {item.renewal_basis_label || 'Validity'}: <span className={recordDateClass}>{displayDate(item.renewal_basis_date, 'not set')}</span>
                      {item.renewal_basis && <VerifiedTag info={(item.date_verification || {})[item.renewal_basis]} />}
                      {item.active_renewal ? ` · ${item.active_renewal.status}` : ''}
                    </div>
                  </div>
                  <div className="text-right shrink-0 space-y-0.5">
                    <div className={`text-[11px] font-bold font-mono ${
                      item.current_status === 'Expired' || item.days_to_expiry < 0 ? 'text-rose-800'
                        : item.days_to_expiry <= 7 ? 'text-rose-800'
                          : item.days_to_expiry <= 15 ? 'text-amber-800' : 'text-blue-700'
                    }`}>
                      {item.current_status === 'Expired'
                        ? 'Expired'
                        : (item.days_to_expiry < 0 ? `${-item.days_to_expiry}d past due` : `${item.days_to_expiry}d left`)}
                    </div>
                    {['Approved', 'Expired'].includes(item.current_status) && (
                      <button
                        type="button"
                        onClick={(e) => { e.stopPropagation(); onRenewal(item); }}
                        className={linkBtn}
                      >
                        {item.active_renewal ? 'Manage renewal' : (canModifyApproval(currentUser, item) ? 'File renewal' : 'View renewals')}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 12. VIEW COMPONENT: REPORTS & CSV EXPORT (Section 7 Requirement)
// ============================================================================
function ReportsView({ projects, authorities, users, stats, syncVersion, showToast }) {
  const [selectedReport, setSelectedReport] = useState('project_status');
  const [reportData, setReportData] = useState(null);
  const [reportError, setReportError] = useState(null);
  const noFilters = { project_id: '', authority_id: '', assigned_to_id: '', status: '', priority: '' };
  const [reportFilters, setReportFilters] = useState(noFilters);
  const [exportingCsv, setExportingCsv] = useState(false);
  const reportQuery = queryString(reportFilters);
  const filtersActive = reportQuery !== '';

  // Reports are computed on the server, so refetch them on mount and whenever App reports a
  // change (syncVersion). The previous report stays visible while the refetch runs.
  useEffect(() => {
    let ignore = false;
    apiGet('/api/reports/summary' + (reportQuery ? `?${reportQuery}` : ''))
      .then(d => {
        if (ignore) return;
        setReportData(d);
        setReportError(null);
      })
      .catch(err => {
        if (ignore) return;
        console.error(err);
        setReportError(err.message);
        showToast(`Could not load reports: ${err.message}`, 'error');
      });
    return () => { ignore = true; };
  }, [syncVersion, reportQuery]);

  const reportsList = [
    { id: 'project_status', label: '1. Project-Wise Approval Status', desc: 'Total clearances, approved, pending, and overdue rates per development' },
    { id: 'authority_status', label: '2. Authority-Wise Compliance Speed', desc: 'Disposal efficiency across AAI, Irrigation, SEIAA, Fire, HMDA, Telangana RERA, TSPCB' },
    { id: 'pending_overdue', label: '3. Pending and Overdue Approvals', desc: 'Action queue of incomplete statutory clearances sorted by urgency' },
    { id: 'employee_assigned', label: '4. Employee-Wise Assigned Workload', desc: 'Clearance distribution across legal managers and executives' },
    { id: 'upcoming_renewals', label: '5. Upcoming Expiries & Renewals Schedule', desc: '5-year validity timelines and renewal obligations' },
    { id: 'all_approvals', label: '6. Master Statutory Approval Directory', desc: 'Complete master registry with fees, challans, and reference numbers' },
    { id: 'priority_escalation', label: '7. Priority & Escalation', desc: 'Open approvals by effective priority, with the reason for any automatic escalation' },
    { id: 'expedite_requests', label: '8. Expedite Requests', desc: 'Who asked for an expedite, why, and how quickly it was decided' },
    { id: 'renewal_cycles', label: '9. Renewal Cycles', desc: 'Every renewal cycle with its status and the validity it renewed' }
  ];

  const handleExportCSV = async () => {
    if (exportingCsv) return;
    setExportingCsv(true);
    await downloadCsv(`/api/reports/export-csv?${queryString({ type: selectedReport, ...reportFilters })}`, `${selectedReport}.csv`, showToast);
    setExportingCsv(false);
  };
  const setFilter = (field) => (e) => setReportFilters({ ...reportFilters, [field]: e.target.value });

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Statutory Reports &amp; Data Export</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Board-ready compliance audits, authority clearance statistics, and RFC-4180 compliant CSV exports
          </p>
        </div>
        <button
          onClick={handleExportCSV}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-emerald-700 hover:bg-emerald-800 text-white rounded-lg text-xs font-semibold shadow-sm transition"
        >
          <Icon name="download" className="w-3.5 h-3.5" />
          <span>Export CSV</span>
        </button>
      </div>

      {/* Filters: apply to every report preview and to the CSV export */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 flex flex-wrap items-end gap-3 text-xs" data-testid="report-filters">
        <label className="space-y-1"><span className="block font-bold text-slate-600">Project</span>
          <select value={reportFilters.project_id} onChange={setFilter('project_id')} className={selectClass} data-testid="report-filter-project">
            <option value="">All projects</option>
            {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Authority</span>
          <select value={reportFilters.authority_id} onChange={setFilter('authority_id')} className={selectClass} data-testid="report-filter-authority">
            <option value="">All authorities</option>
            {authorities.map(a => <option key={a.id} value={a.id}>{a.short_name}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Assigned to</span>
          <select value={reportFilters.assigned_to_id} onChange={setFilter('assigned_to_id')} className={selectClass} data-testid="report-filter-assignee">
            <option value="">Everyone</option>
            {users.filter(u => CASE_WORKER_ROLES.includes(u.role)).map(u => <option key={u.id} value={u.id}>{u.name}{u.active ? '' : ' (inactive)'}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Status</span>
          <select value={reportFilters.status} onChange={setFilter('status')} className={selectClass} data-testid="report-filter-status">
            <option value="">Any status</option>
            {REPORT_STATUS_OPTIONS.map(s => <option key={s} value={s}>{s}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Priority</span>
          <select value={reportFilters.priority} onChange={setFilter('priority')} className={selectClass} data-testid="report-filter-priority">
            <option value="">Any priority</option>
            {REPORT_PRIORITY_OPTIONS.map(p => <option key={p} value={p}>{p}</option>)}
          </select></label>
        {filtersActive && (
          <button onClick={() => setReportFilters(noFilters)} className="text-slate-500 underline pb-1.5" data-testid="report-filter-reset">Clear filters</button>
        )}
        <span className="ml-auto text-[11px] text-slate-500 pb-1.5">
          {filtersActive ? 'Filters apply to every report and to the CSV download.' : 'No filters: every approval is included.'}
        </span>
      </div>

      {/* Selectable Report Types */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {reportsList.map(r => (
          <div
            key={r.id}
            onClick={() => setSelectedReport(r.id)}
            className={`p-4 rounded-xl border cursor-pointer transition ${
              selectedReport === r.id
                ? 'bg-brand-50 border-brand-300 shadow-sm'
                : 'bg-white border-slate-200 hover:border-brand-300 hover:shadow-sm'
            }`}
          >
            <div className="flex items-start justify-between gap-2 mb-1">
              <span className={`text-sm font-bold leading-snug ${selectedReport === r.id ? 'text-brand-800' : 'text-slate-900'}`}>
                {r.label}
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-semibold shrink-0">CSV</span>
            </div>
            <p className="text-xs text-slate-500 leading-snug">{r.desc}</p>
          </div>
        ))}
      </div>

      {/* Dynamic Tabular Preview of Selected Report */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <div>
            <h3 className="font-bold text-slate-900 text-sm">
              {reportsList.find(r => r.id === selectedReport)?.label}
            </h3>
            <p className="text-[11px] text-slate-500">Live preview of synchronized data</p>
          </div>
          <button
            onClick={handleExportCSV}
            className="flex items-center gap-1.5 px-3 py-1 bg-white border border-slate-300 hover:bg-slate-50 text-slate-800 rounded text-xs font-semibold"
          >
            <Icon name="download" className="w-3.5 h-3.5" />
            <span>Download CSV</span>
          </button>
        </div>

        <div className="overflow-x-auto p-4">
          {!reportData ? (
            <div className="p-8 text-center text-xs text-slate-500">
              {reportError ? `Could not load report data: ${reportError}` : 'Loading report data...'}
            </div>
          ) : selectedReport === 'project_status' ? (
            <table className="cscd-table text-left text-xs">
              <thead>
                <tr className={tableHeaderClass}>
                  <th className={tableThClass}>Code</th>
                  <th className={tableThClass}>Project Name</th>
                  <th className={tableThClass}>Manager</th>
                  <th className={`${tableThClass} text-center`}>Total</th>
                  <th className={`${tableThClass} text-center`}>Approved</th>
                  <th className={`${tableThClass} text-center`}>Submitted</th>
                  <th className={`${tableThClass} text-center`}>Under Review</th>
                  <th className={`${tableThClass} text-center`}>Clarification Required</th>
                  <th className={`${tableThClass} text-center`}>Overdue</th>
                </tr>
              </thead>
              <tbody className={tableBodyClass}>
                {reportData.project_report?.map(p => (
                  <tr key={p.id} className={tableRowClass}>
                    <td className={`py-3 px-3 ${recordDateMutedClass} !text-brand-700`}>{p.code}</td>
                    <td className={`py-3 px-3 ${recordTitleClass}`}>{p.name}</td>
                    <td className="py-3 px-3 text-slate-800 font-semibold">{p.project_manager}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-slate-900">{p.total_approvals}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-emerald-700">{p.approved}</td>
                    <td className="py-3 px-3 text-center font-mono font-semibold text-blue-700">{p.submitted}</td>
                    <td className="py-3 px-3 text-center font-mono font-semibold text-purple-700">{p.under_review}</td>
                    <td className="py-3 px-3 text-center font-mono font-semibold text-orange-700">{p.clarification_req}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-rose-700">{p.overdue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : selectedReport === 'authority_status' ? (
            <table className="cscd-table text-left text-xs">
              <thead>
                <tr className={tableHeaderClass}>
                  <th className={tableThClass}>Authority Code</th>
                  <th className={tableThClass}>Department Name</th>
                  <th className={tableThClass}>Official Portal</th>
                  <th className={`${tableThClass} text-center`}>Total Files</th>
                  <th className={`${tableThClass} text-center`}>Approved</th>
                  <th className={`${tableThClass} text-center`}>Under Review</th>
                  <th className={`${tableThClass} text-center`}>Clarification Required</th>
                  <th className={`${tableThClass} text-center`}>Overdue</th>
                </tr>
              </thead>
              <tbody className={tableBodyClass}>
                {reportData.authority_report?.map(a => (
                  <tr key={a.id} className={tableRowClass}>
                    <td className="py-3 px-3">
                      <AuthorityLabel code={a.code} name={a.short_name} size="md" />
                    </td>
                    <td className={`py-3 px-3 ${recordTitleClass}`}>{a.name}</td>
                    <td className="py-3 px-3 text-slate-700 font-semibold">{a.portal_name}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-slate-900">{a.total_approvals}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-emerald-700">{a.approved}</td>
                    <td className="py-3 px-3 text-center font-mono font-semibold text-purple-700">{a.under_review}</td>
                    <td className="py-3 px-3 text-center font-mono font-semibold text-orange-700">{a.clarification_req}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-rose-700">{a.overdue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : selectedReport === 'employee_assigned' ? (
            <table className="cscd-table text-left text-xs">
              <thead>
                <tr className={tableHeaderClass}>
                  <th className={tableThClass}>Employee Name</th>
                  <th className={tableThClass}>Role</th>
                  <th className={tableThClass}>Email</th>
                  <th className={`${tableThClass} text-center`}>Total Assigned</th>
                  <th className={`${tableThClass} text-center`}>Approved</th>
                  <th className={`${tableThClass} text-center`}>Open</th>
                  <th className={`${tableThClass} text-center`}>Overdue</th>
                </tr>
              </thead>
              <tbody className={tableBodyClass}>
                {reportData.employee_report?.map(e => (
                  <tr key={e.id} className={tableRowClass}>
                    <td className={`py-3 px-3 ${recordTitleClass}`}>{e.name}</td>
                    <td className="py-3 px-3 text-slate-800 font-semibold">{e.role}</td>
                    <td className={`py-3 px-3 ${recordDateMutedClass}`}>{e.email}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-slate-900">{e.total_assigned}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-emerald-700">{e.completed}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-amber-700">{e.pending}</td>
                    <td className="py-3 px-3 text-center font-mono font-bold text-rose-700">{e.overdue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : REPORT_TABLES[selectedReport] ? (
            <ReportTable columns={REPORT_TABLES[selectedReport].columns} rows={reportData[REPORT_TABLES[selectedReport].key]} />
          ) : (
            <div className="p-4 text-center text-xs text-slate-600">
              Complete data ready for download. Click the <strong>Download CSV</strong> button above to save the full RFC-4180 export file to your device.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 13. VIEW COMPONENT: USERS, AUTHORITIES & SETTINGS
// ============================================================================
function UsersSettingsView({ users, authorities, currentUser, onRefresh, showToast }) {
  const [activeTab, setActiveTab] = useState('users');

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="pb-2 border-b border-slate-200">
        <h1 className="text-xl font-bold text-slate-900 tracking-tight">Users, Roles &amp; System Configuration</h1>
        <p className="text-xs text-slate-500 mt-0.5">
          Role-based access configuration, statutory authority directory, and organization compliance governance
        </p>
      </div>

      {/* Tabs */}
      <div className="border-b border-slate-200 flex flex-wrap gap-4 text-xs font-semibold">
        <button
          onClick={() => setActiveTab('users')}
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'users' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="userCheck" className="w-3.5 h-3.5" />
          <span>Personnel ({users.length})</span>
        </button>
        <button
          onClick={() => setActiveTab('authorities')}
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'authorities' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="shield" className="w-3.5 h-3.5" />
          <span>Authorities ({authorities.length})</span>
        </button>
        <button
          onClick={() => setActiveTab('profile')}
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'profile' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="settings" className="w-3.5 h-3.5" />
          <span>Corporate profile</span>
        </button>
        <button
          onClick={() => setActiveTab('roles')}
          data-testid="roles-tab"
          className={`pb-2.5 border-b-2 flex items-center gap-1.5 transition ${
            activeTab === 'roles' ? 'border-brand-800 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Icon name="approvals" className="w-3.5 h-3.5" />
          <span>Roles &amp; permissions</span>
        </button>
      </div>

      {/* Tab 1: Users Directory */}
      {activeTab === 'users' && (
        <UserDirectory users={users} currentUser={currentUser} onRefresh={onRefresh} showToast={showToast} />
      )}

      {/* Tab 2: Statutory Authorities Directory */}
      {activeTab === 'authorities' && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {authorities.map(a => (
            <div key={a.id} className="bg-white rounded-xl border border-slate-200 p-4 hover:border-brand-300 hover:shadow-sm transition space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <AuthorityLabel code={a.code} name={a.short_name} size="md" />
                <span className="text-[11px] font-mono font-semibold text-slate-500 shrink-0">
                  {a.approvals_count || 0} apps
                </span>
              </div>
              <div>
                <h4 className="font-bold text-slate-900 text-sm leading-snug">{a.name}</h4>
                <p className="text-xs text-slate-500 mt-1 leading-snug line-clamp-2">{a.description}</p>
              </div>
              <div className="pt-2.5 border-t border-slate-100 space-y-0.5 text-xs">
                <div className="text-slate-500">Portal: <strong className="text-brand-700">{a.portal_name}</strong></div>
                <div className="text-slate-500 font-mono truncate">{a.contact_email}</div>
                <div className="text-slate-500 font-mono">{a.contact_phone}</div>
                <div className="text-slate-400 text-[11px] truncate">{a.address}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Tab 4: Roles and permissions */}
      {activeTab === 'roles' && <RolesPanel />}

      {/* Tab 3: Corporate Profile */}
      {activeTab === 'profile' && (
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm max-w-4xl space-y-3 text-xs">
          <h3 className={sectionTitleClass}>Enterprise configuration</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Company name</div>
              <div className="text-slate-900 font-semibold mt-0.5">My Home Group</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Division</div>
              <div className="text-slate-900 font-semibold mt-0.5">Corporate Legal, Land &amp; Statutory Approvals Division</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">State jurisdiction</div>
              <div className="text-slate-900 font-semibold mt-0.5">Telangana State (AAI, Irrigation, SEIAA, Fire, HMDA, RERA, TSPCB)</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-200">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Storage architecture</div>
              <div className="text-slate-900 font-semibold mt-0.5">Local Development File Repository (Enterprise S3/Blob Ready)</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 14. 360-DEGREE APPROVAL WORKFLOW DRAWER (ServiceNow Style)
// ============================================================================
/** Legal Manager only. The reason is stored with the deletion in the audit history. */
function DeleteApprovalDialog({ approval, onCancel, onDeleted }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const trimmed = reason.trim();
  const submit = async () => {
    if (trimmed.length < 5) { setError('Give a reason of at least 5 characters.'); return; }
    setBusy(true);
    setError('');
    try {
      const res = await fetch(`/api/approvals/${approval.id}`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: trimmed }),
      });
      if (!res.ok) { setError(await errorMessage(res, 'Could not delete the approval')); return; }
      onDeleted();
    } catch (err) {
      console.error(err);
      setError('Could not reach the server. Try again.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 p-4" onMouseDown={(e) => { e.stopPropagation(); if (e.target === e.currentTarget && !busy) onCancel(); }}>
      <div className="w-full max-w-md rounded-xl bg-white shadow-2xl p-5 space-y-3" data-testid="delete-approval-dialog">
        <div className="flex items-center gap-2">
          <Icon name="alertTriangle" className="w-5 h-5 text-rose-600" />
          <h3 className="text-base font-bold text-slate-900">Delete {approval.approval_code}?</h3>
        </div>
        <p className="text-xs text-slate-600">
          <strong>{approval.approval_type}</strong> — {approval.project_name}. This removes the approval with its
          documents, renewals and timeline. It cannot be undone. Who deleted it, when, and why is kept in the
          <strong> audit history</strong>.
        </p>
        <div>
          <label htmlFor="delete-reason" className="block text-xs font-bold text-slate-700 mb-1">Reason for deleting <span className="text-rose-600">*</span></label>
          <textarea
            id="delete-reason"
            rows={3}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. Created by mistake / duplicate of LGL-2026-012"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-rose-500"
            autoFocus
          />
          {error && <p className="mt-1 text-[11px] text-rose-700">{error}</p>}
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCancel} disabled={busy} className="px-3 py-1.5 rounded-lg text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button>
          <button type="button" onClick={submit} disabled={busy || trimmed.length < 5} className="px-3 py-1.5 rounded-lg text-sm font-bold text-white bg-rose-600 hover:bg-rose-700 disabled:opacity-50">
            {busy ? 'Deleting…' : 'Delete approval'}
          </button>
        </div>
      </div>
    </div>
  );
}

function checklistSummaryOf(approval) {
  const total = Number(approval.checklist_total) || 0;
  const uploaded = Number(approval.checklist_uploaded) || 0;
  return {
    total, uploaded, pending: total - uploaded,
    percent: total ? Math.round((uploaded * 100) / total) : 0,
    complete: total > 0 && uploaded === total,
  };
}

function ChecklistProgress({ summary, compact = false }) {
  const s = summary || { total: 0, uploaded: 0, percent: 0, complete: false };
  if (!s.total) {
    return compact ? null : <span className="text-[11px] font-semibold text-slate-400">No checklist yet</span>;
  }
  const bar = s.complete ? 'bg-emerald-500' : s.percent >= 50 ? 'bg-sky-500' : 'bg-amber-500';
  const text = s.complete ? 'text-emerald-700' : 'text-slate-700';
  return (
    <div className={`flex items-center gap-2 ${compact ? 'min-w-[6.5rem]' : 'min-w-[9rem]'}`} data-testid="checklist-progress">
      <div className="h-1.5 flex-1 rounded-full bg-slate-200 overflow-hidden">
        <div className={`h-full rounded-full ${bar} transition-all`} style={{ width: `${s.percent}%` }} />
      </div>
      <span className={`text-[11px] font-bold tabular-nums whitespace-nowrap ${text}`}>
        {s.uploaded}/{s.total}{compact ? '' : (s.complete ? ' · Complete' : ` uploaded · ${s.percent}%`)}
      </span>
    </div>
  );
}

function RequiredDocumentsChecklist({ approvalId, checklist, documents, showToast, onChanged }) {
  const [state, setState] = useState(checklist || { items: [], summary: null, can_edit: false });
  const [newName, setNewName] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (checklist) setState(checklist); }, [checklist]);

  const items = state.items || [];
  const canEdit = !!state.can_edit;
  const docs = documents || [];

  const run = async (url, method, body) => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await apiSend(url, method, body);
      setState(res);
      if (onChanged) onChanged();
      return true;
    } catch (err) {
      showToast(err.message, 'error');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const addItem = async (e) => {
    e.preventDefault();
    const name = newName.trim();
    if (name.length < 2) { showToast('Enter the document name.', 'error'); return; }
    if (await run(`/api/approvals/${approvalId}/checklist`, 'POST', { name })) setNewName('');
  };
  const toggle = (item) => run(`/api/checklist/${item.id}`, 'PATCH',
    { status: item.status === 'Uploaded' ? 'Pending' : 'Uploaded' });
  const linkDoc = (item, docId) => run(`/api/checklist/${item.id}`, 'PATCH',
    { document_id: docId ? Number(docId) : null });
  const remove = (item) => {
    if (!window.confirm(`Remove "${item.name}" from the checklist?`)) return;
    run(`/api/checklist/${item.id}`, 'DELETE');
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4" data-testid="required-documents-checklist">
      <div className="flex items-center justify-between gap-3 mb-2 flex-wrap">
        <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
          Required documents ({items.length})
        </div>
        <ChecklistProgress summary={state.summary} />
      </div>

      {items.length === 0 ? (
        <div className="text-xs text-slate-400 py-1">
          No required documents listed yet.{canEdit ? ' Add the documents the authority needs below.' : ''}
        </div>
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map(item => {
            const uploaded = item.status === 'Uploaded';
            return (
              <li key={item.id} className="py-2 flex items-center gap-2 text-xs" data-testid="checklist-item">
                <button
                  type="button"
                  onClick={() => canEdit && toggle(item)}
                  disabled={!canEdit || busy}
                  aria-pressed={uploaded}
                  title={canEdit ? (uploaded ? 'Mark as pending' : 'Mark as uploaded') : item.status}
                  className={`h-5 w-5 shrink-0 rounded-md border-2 flex items-center justify-center transition ${
                    uploaded ? 'bg-emerald-500 border-emerald-500 text-white' : 'bg-white border-slate-300'
                  } ${canEdit ? 'hover:border-emerald-500' : 'cursor-default'}`}
                  data-testid="checklist-toggle"
                >
                  {uploaded && <Icon name="check" className="w-3.5 h-3.5" />}
                </button>
                <div className="min-w-0 flex-1">
                  <div className={`font-semibold truncate ${uploaded ? 'text-slate-500 line-through decoration-slate-300' : 'text-slate-900'}`}>
                    {item.name}
                  </div>
                  {item.document_code && (
                    <div className="text-[10px] text-slate-500 truncate">
                      File: {item.document_code}{item.document_title ? ` — ${item.document_title}` : ''}
                    </div>
                  )}
                </div>
                <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                  uploaded ? 'bg-emerald-50 text-emerald-700 border border-emerald-200' : 'bg-amber-50 text-amber-800 border border-amber-200'
                }`}>
                  {item.status}
                </span>
                {canEdit && docs.length > 0 && (
                  <select
                    value={item.document_id || ''}
                    onChange={(e) => linkDoc(item, e.target.value)}
                    disabled={busy}
                    className="shrink-0 max-w-[8.5rem] bg-white border border-slate-200 rounded-md px-1.5 py-1 text-[11px]"
                    title="Link an uploaded file"
                    aria-label={`Link a file to ${item.name}`}
                  >
                    <option value="">Link file…</option>
                    {docs.map(d => <option key={d.id} value={d.id}>{d.document_code} — {d.title}</option>)}
                  </select>
                )}
                {canEdit && (
                  <button
                    type="button"
                    onClick={() => remove(item)}
                    disabled={busy}
                    className="shrink-0 p-1 text-slate-400 hover:text-rose-600"
                    title="Remove from checklist"
                    aria-label={`Remove ${item.name}`}
                  >
                    <Icon name="x" className="w-3.5 h-3.5" />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {canEdit && (
        <form onSubmit={addItem} className="mt-2 flex items-center gap-2">
          <input
            type="text"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            maxLength={150}
            placeholder="Add a required document (e.g. Site plan, Ownership deed)"
            className="flex-1 min-w-0 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs"
            data-testid="checklist-new-name"
          />
          <button
            type="submit"
            disabled={busy || newName.trim().length < 2}
            className="px-3 py-1.5 bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white rounded-lg text-xs font-bold shadow-sm flex items-center gap-1"
            data-testid="checklist-add"
          >
            <Icon name="plus" className="w-3.5 h-3.5" />
            Add
          </button>
        </form>
      )}
    </div>
  );
}

function ApprovalDetailDrawer({ approvalId, currentUser, users, syncVersion, onClose, onStatusChange, onAssign, onUploadDoc, onPreviewDoc, onReviewChanged, onWorkflowChanged, onRecordDate, showToast }) {
  const [data, setData] = useState(null);
  const [reviewComments, setReviewComments] = useState('');
  const [reviewStatus, setReviewStatus] = useState('Review Approved');
  const reviewInFlight = useRef(false);
  const loadedFor = useRef(null); // id of the approval currently held in `data`
  const [confirmDelete, setConfirmDelete] = useState(false);

  // The drawer keeps its own copy of the approval (documents, activity, deadlines), so it
  // refetches when the approval changes or when App reports a change (syncVersion). If the
  // approval can no longer be loaded (for example it was deleted) the drawer closes.
  useEffect(() => {
    let ignore = false;
    apiGet(`/api/approvals/${approvalId}`)
      .then(d => {
        if (ignore) return;
        loadedFor.current = Number(approvalId);
        setData(d);
      })
      .catch(err => {
        if (ignore) return;
        console.error(err);
        showToast(`Could not load approval: ${err.message}`, 'error');
        // Close when the approval is gone (404) or was never loaded; after a transient
        // failure while it is already on screen, keep showing what we have.
        if (err.status === 404 || loadedFor.current !== Number(approvalId)) onClose();
      });
    return () => { ignore = true; };
  }, [approvalId, syncVersion]);

  // Never show another approval's data while this one is loading.
  if (!data || Number(data.id) !== Number(approvalId)) return null;

  const handleInternalReviewSubmit = async () => {
    if (reviewInFlight.current) return;
    reviewInFlight.current = true;
    try {
      const res = await fetch(`/api/approvals/${approvalId}/internal-review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          internal_review_status: reviewStatus,
          internal_reviewer_id: currentUser.id,
          internal_reviewer_name: currentUser.name,
          internal_review_comments: reviewComments,
          user_name: currentUser.name,
          user_role: currentUser.role
        })
      });
      if (res.ok) {
        showToast("Internal review sign-off recorded.");
        onReviewChanged();
      } else {
        showToast(await errorMessage(res, 'Failed to record internal review'), 'error');
      }
    } catch (e) {
      console.error(e);
      showToast('Error recording internal review', 'error');
    } finally {
      reviewInFlight.current = false;
    }
  };

  const verification = data.date_verification || {};
  const verifiedHistory = data.verified_deadlines || [];
  const docById = (id) => (data.documents || []).find(d => d.id === id);
  const assigneeLabel = (data.assignees && data.assignees.length)
    ? data.assignees.map(a => a.name).filter(Boolean).join(', ')
    : (data.assigned_to_name || 'Unassigned');
  const showsRenewal = ['Approved', 'Expired'].includes(data.current_status);
  const renewalDays = showsRenewal && data.renewal_required === 1 ? daysFromToday(data.renewal_due_date) : null;
  const expiryDays = showsRenewal ? daysFromToday(data.validity_expiry_date) : null;
  const deadlineDays = daysFromToday(data.official_deadline);
  const preSubmission = ['Draft', 'Documents Pending', 'Ready for Submission'].includes(data.current_status);
  const submissionDelayed = preSubmission && data.official_deadline && data.official_deadline < appToday;
  const renewalTone = renewalDays == null ? 'slate'
    : renewalDays < 0 ? 'rose'
      : renewalDays <= 7 ? 'orange'
        : renewalDays <= 30 ? 'amber'
          : 'emerald';
  const expiryTone = expiryDays == null ? 'slate'
    : expiryDays < 0 ? 'rose'
      : expiryDays <= 30 ? 'amber'
        : 'emerald';
  const renewalChipValue = !showsRenewal || data.renewal_required !== 1
    ? '—'
    : (renewalDays == null ? 'TBD'
      : renewalDays < 0 ? `${Math.abs(renewalDays)}d late`
        : renewalDays === 0 ? 'Today'
          : `${renewalDays} days`);
  const signOffApproved = data.internal_review_status === 'Review Approved';
  const signOffChanges = data.internal_review_status === 'Changes Requested';

  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-slate-900/40 backdrop-blur-sm flex justify-end" onMouseDown={backdropClose(onClose)}>
      {confirmDelete && (
        <DeleteApprovalDialog
          approval={data}
          onCancel={() => setConfirmDelete(false)}
          onDeleted={() => {
            setConfirmDelete(false);
            showToast(`${data.approval_code} deleted. The deletion is recorded in the audit history.`);
            onWorkflowChanged && onWorkflowChanged();
            onClose();
          }}
        />
      )}
      <div className="w-full max-w-3xl bg-white shadow-2xl flex flex-col h-full animate-in slide-in-from-right duration-200" onMouseDown={(e) => e.stopPropagation()}>
        
        {/* Vivid status hero */}
        <div className={`px-5 pt-4 pb-4 bg-gradient-to-br ${statusHeroGradient(data.current_status)} text-white flex-shrink-0 relative overflow-hidden`}>
          <div className="absolute inset-0 opacity-20 bg-[radial-gradient(circle_at_top_right,white,transparent_55%)] pointer-events-none" />
          <div className="relative flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2 mb-2">
                <span className="font-mono text-[11px] font-bold bg-black/25 text-white px-2.5 py-1 rounded-full border border-white/20">
                  {data.approval_code}
                </span>
                <span className="text-[11px] font-bold uppercase tracking-wide text-white/90 truncate">
                  {data.project_name}
                </span>
                <div className="ml-auto sm:ml-0">
                  <StatusBadge status={data.current_status} className="!shadow-md" />
                </div>
              </div>
              <div className="flex items-center gap-2 min-w-0">
                <h2 className="text-xl font-bold text-white leading-tight truncate">{data.approval_type}</h2>
                {isCustomApproval(data) && <CustomApprovalBadge className="!bg-white/90" />}
              </div>
              <div className="mt-1 text-[12px] text-white/85 font-medium truncate">
                Authority: {data.authority_short_name || data.authority_name || '—'}
                <span className="text-white/50"> · </span>
                Reference: {data.reference_number || 'Pending'}
              </div>
              <div className="mt-2.5 flex flex-wrap items-center gap-2">
                <PriorityBadge priority={data.priority} auto={!!data.priority_reason} reason={data.priority_reason} expedited={!!data.expedited} manual={!!data.priority_manual} />
                {canModifyApproval(currentUser, data) && (
                  <>
                    <button
                      onClick={() => onStatusChange(data)}
                      className="px-2.5 py-1 bg-white text-slate-900 hover:bg-white/90 rounded-lg text-xs font-bold shadow-sm"
                    >
                      Change status
                    </button>
                    {isPrivilegedRole(currentUser) && (
                      <button
                        onClick={() => onAssign(data)}
                        className="px-2.5 py-1 bg-white/15 hover:bg-white/25 text-white rounded-lg text-xs font-semibold border border-white/25"
                      >
                        Reassign
                      </button>
                    )}
                  </>
                )}
                {isPrivilegedRole(currentUser) && (
                  <button
                    onClick={() => setConfirmDelete(true)}
                    className="px-2.5 py-1 bg-rose-600/90 hover:bg-rose-600 text-white rounded-lg text-xs font-semibold border border-white/25"
                    data-testid="delete-approval"
                  >
                    Delete
                  </button>
                )}
              </div>
            </div>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-white/70 hover:text-white hover:bg-white/15 transition shrink-0"
              aria-label="Close"
            >
              <Icon name="xCircle" className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-slate-100/80">
          
          <div className="bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 p-4 rounded-xl border border-slate-700 shadow-inner">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-sky-300/90 mb-2 flex items-center gap-1.5">
              <Icon name="mapPin" className="w-3.5 h-3.5" />
              Workflow track
            </div>
            <div className="rounded-xl bg-white/95 backdrop-blur p-3 border border-white/40">
              <ChevronPipelineTracker
                currentStatus={data.current_status}
                approvalType={data.approval_type}
                projectName={data.project_name}
                assigneeName={assigneeLabel === 'Unassigned' ? '' : assigneeLabel}
                renewals={data.renewals}
                validityExpiry={data.validity_expiry_date}
              />
            </div>
          </div>

          {/* At-a-glance metrics — renewal chips only after Approved */}
          <div className="grid grid-cols-3 gap-2">
            {showsRenewal ? (
              <>
                <DrawerMetricChip icon="clock" label="Renewal due" value={renewalChipValue} tone={renewalTone} />
                <DrawerMetricChip icon="calendar" label="Expiry date" value={formatDayShort(data.validity_expiry_date) || '—'} tone={expiryTone} />
                <DrawerMetricChip
                  icon="shield"
                  label="Lead period"
                  value={data.renewal_required === 1
                    ? leadPeriodLabel(data.authority_lead_period, data.authority_lead_unit)
                    : '—'}
                  tone={data.renewal_required === 1 ? 'emerald' : 'slate'}
                />
              </>
            ) : (
              <>
                <DrawerMetricChip
                  icon="calendar"
                  label="Submission deadline"
                  value={formatDayShort(data.official_deadline) || '—'}
                  tone={submissionDelayed ? 'rose' : (deadlineDays != null && deadlineDays <= 7 ? 'orange' : 'slate')}
                />
                <DrawerMetricChip
                  icon="clock"
                  label="File by"
                  value={submissionDelayed
                    ? `${Math.abs(deadlineDays)}d late`
                    : (deadlineDays == null ? '—' : (deadlineDays === 0 ? 'Today' : `${deadlineDays}d left`))}
                  tone={submissionDelayed ? 'rose' : 'slate'}
                />
                <DrawerMetricChip
                  icon="shield"
                  label="Renewal tracking"
                  value="After Approved"
                  tone="slate"
                />
              </>
            )}
          </div>

          {/* Permit / approval information */}
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4">
            <div className="flex items-center justify-between mb-3">
              <div className="text-[11px] font-bold uppercase tracking-wide text-slate-800">Approval details</div>
              {isPrivilegedRole(currentUser) && (
                <button type="button" onClick={() => onRecordDate(data)} className="text-[11px] text-brand-700 hover:text-brand-900 font-semibold flex items-center gap-1">
                  <Icon name="plus" className="w-3.5 h-3.5" />
                  Record verified date
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 gap-x-4 gap-y-3.5">
              <DrawerInfoTile label="Project" accent="sky">
                {data.project_name}
                <div className="text-[11px] font-semibold text-slate-500 mt-0.5">{data.project_code}</div>
              </DrawerInfoTile>
              <DrawerInfoTile label="Authority" accent="brand">
                <AuthorityLabel
                  code={data.authority_code}
                  name={data.authority_short_name || data.authority_name}
                  size="md"
                />
              </DrawerInfoTile>
              <DrawerInfoTile label="Assigned to" accent="emerald">
                {assigneeLabel}
                {data.assigned_by_name && (
                  <div className="text-[11px] font-medium text-slate-500 mt-0.5">by {data.assigned_by_name}</div>
                )}
              </DrawerInfoTile>
              <DrawerInfoTile label="Submitted" accent="amber">
                {displayDate(data.submission_date)}
              </DrawerInfoTile>
              <DrawerInfoTile label="Fees / challan" accent="slate">
                Rs. {data.fee_amount?.toLocaleString() || '0'}
                {data.challan_number ? (
                  <div className="text-[11px] font-semibold text-slate-500 mt-0.5">{data.challan_number}</div>
                ) : null}
              </DrawerInfoTile>
              <DrawerInfoTile label="Internal code" accent="brand">
                <span className="font-mono text-brand-700">{data.approval_code}</span>
              </DrawerInfoTile>
            </div>
          </div>

          {/* Key dates — renewal / validity only after Approved */}
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4">
            <div className="text-[11px] font-bold uppercase tracking-wide text-slate-800 mb-3">Key dates</div>
            <div className={`grid grid-cols-1 ${showsRenewal ? 'sm:grid-cols-3' : 'sm:grid-cols-2'} gap-2.5`}>
              <div className={`rounded-xl border p-3 ${
                submissionDelayed ? 'bg-rose-50 border-rose-200' : 'bg-slate-50 border-slate-200'
              }`}>
                <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">Official submission deadline</div>
                <div className={`mt-1 text-base font-bold ${submissionDelayed ? 'text-rose-800' : 'text-slate-900'}`}>
                  {displayDate(data.official_deadline, 'Not set')}
                </div>
                <div className="mt-1 flex items-center gap-1 flex-wrap">
                  <VerifiedTag info={verification.official_deadline} />
                  {data.official_deadline && !verification.official_deadline && (
                    <span className="text-[10px] text-slate-500">Unverified</span>
                  )}
                  {submissionDelayed && <span className="text-[10px] font-bold text-rose-800">Submission delayed</span>}
                </div>
              </div>
              {showsRenewal ? (
                <>
                  <div className={`rounded-xl border p-3 ${
                    expiryTone === 'rose' ? 'bg-rose-50 border-rose-200'
                      : expiryTone === 'amber' ? 'bg-amber-50 border-amber-200'
                        : 'bg-emerald-50 border-emerald-200'
                  }`}>
                    <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">Validity / expiry</div>
                    <div className={`mt-1 text-base font-bold ${
                      expiryTone === 'rose' ? 'text-rose-800'
                        : expiryTone === 'amber' ? 'text-amber-800'
                          : 'text-emerald-800'
                    }`}>
                      {displayDate(data.validity_expiry_date)}
                    </div>
                    <div className="mt-1 flex items-center gap-1 flex-wrap">
                      <VerifiedTag info={verification.validity_expiry_date} />
                      {data.certificate_issue_date && (
                        <span className="text-[10px] text-slate-500">Issued {displayDate(data.certificate_issue_date)}</span>
                      )}
                    </div>
                  </div>
                  <div className={`rounded-xl border p-3 ${
                    data.renewal_required !== 1 ? 'bg-slate-50 border-slate-200'
                      : renewalTone === 'rose' ? 'bg-rose-50 border-rose-200'
                        : renewalTone === 'orange' || renewalTone === 'amber' ? 'bg-orange-50 border-orange-200'
                          : 'bg-emerald-50 border-emerald-200'
                  }`}>
                    <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">Renewal due</div>
                    <div className={`mt-1 text-base font-bold ${
                      data.renewal_required !== 1 ? 'text-slate-700'
                        : renewalTone === 'rose' ? 'text-rose-800'
                          : renewalTone === 'orange' || renewalTone === 'amber' ? 'text-orange-700'
                            : 'text-emerald-800'
                    }`}>
                      {data.renewal_required === 1 ? displayDate(data.renewal_due_date, 'TBD') : 'Not required'}
                    </div>
                    <div className="mt-1 text-[11px] font-semibold text-slate-600">
                      {data.renewal_required === 1 && data.renewal_due_date
                        ? daysRemainingLabel(data.renewal_due_date)
                        : null}
                    </div>
                    <div className="mt-1 flex items-center gap-1 flex-wrap">
                      <VerifiedTag info={verification.renewal_due_date} />
                    </div>
                  </div>
                </>
              ) : (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">Renewal / validity</div>
                  <div className="mt-1 text-sm font-semibold text-slate-700">Starts when Approved</div>
                  <p className="mt-1 text-[11px] text-slate-500 leading-snug">
                    Certificate issue date, validity expiry and lead period are collected when the status moves to Approved.
                  </p>
                </div>
              )}
            </div>
            {data.preparation_should_begin && ['Approved', 'Expired'].includes(data.current_status) && (
              <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2.5 text-[12px] text-amber-950 flex items-start gap-2">
                <Icon name="alertTriangle" className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold">Action required — </span>
                  renewal preparation should begin
                  {data.renewal_due_date ? ` (due ${displayDate(data.renewal_due_date)})` : ''}.
                </div>
              </div>
            )}
            {verifiedHistory.length > 0 && (
              <DrawerCollapse title={`Verification history (${verifiedHistory.length})`} defaultOpen={false} testId="drawer-verification-history">
                <div className="space-y-1.5">
                  {verifiedHistory.map(v => {
                    const source = v.source_document_id ? docById(v.source_document_id) : null;
                    const type = REGULATORY_DATE_TYPES.find(t => t.value === (v.date_type || 'official_deadline'));
                    return (
                      <div key={v.id} className="text-[11px] text-slate-600">
                        <div>
                          <span className="font-medium text-slate-800">{type ? type.label : v.date_type}</span>
                          <span className="font-mono text-slate-700">
                            {' '}{v.previous_date ? `${displayDate(v.previous_date)} → ` : ''}{displayDate(v.verified_deadline_date)}
                          </span>
                          <span className="text-slate-500"> · {v.statutory_act_reference} · {v.entered_by}</span>
                          {v.entered_date ? <span className="text-slate-500"> · {displayDate(v.entered_date)}</span> : null}
                          {source ? <span className="text-slate-500"> · {source.document_code}</span> : null}
                        </div>
                        {v.regulatory_notes ? <div className="text-slate-500 italic mt-0.5">{v.regulatory_notes}</div> : null}
                      </div>
                    );
                  })}
                </div>
              </DrawerCollapse>
            )}
          </div>

          {/* Priority controls only (badge already in hero) */}
          <PriorityPanel data={data} currentUser={currentUser} onChanged={onWorkflowChanged} showToast={showToast} compact />
          <ExpeditePanel data={data} currentUser={currentUser} syncVersion={syncVersion} onChanged={onWorkflowChanged} showToast={showToast} />
          <RenewalPanel data={data} currentUser={currentUser} syncVersion={syncVersion} onChanged={onWorkflowChanged} showToast={showToast} />

          <DrawerCollapse title="Remarks" defaultOpen={false} testId="drawer-remarks">
            <div className="text-xs font-mono text-slate-800 whitespace-pre-line leading-relaxed">
              {data.remarks || 'No remarks added yet.'}
            </div>
          </DrawerCollapse>

          {/* Legal sign-off — vivid status card */}
          <div className={`rounded-2xl border shadow-sm p-4 space-y-3 ${
            signOffApproved ? 'bg-emerald-50/40 border-emerald-200'
              : signOffChanges ? 'bg-orange-50/50 border-orange-200'
                : 'bg-white border-slate-200'
          }`}>
            <div className="flex items-center justify-between gap-2">
              <div className="text-[11px] font-bold uppercase tracking-wide text-slate-800">Legal sign-off</div>
              <span className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold ${
                signOffApproved ? 'bg-emerald-600 text-white'
                  : signOffChanges ? 'bg-orange-500 text-white'
                    : 'bg-slate-200 text-slate-700'
              }`}>
                {signOffApproved ? <Icon name="checkCircle" className="w-3.5 h-3.5" /> : null}
                {data.internal_review_status || 'Pending'}
              </span>
            </div>

            {data.internal_reviewer_name ? (
              <div className="flex items-start gap-3 rounded-xl bg-white border border-slate-200 px-3 py-2.5">
                <span className={`mt-0.5 inline-flex h-8 w-8 items-center justify-center rounded-full ${
                  signOffApproved ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'
                }`}>
                  <Icon name="userCheck" className="w-4 h-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-[13px] font-bold text-slate-900">{data.internal_reviewer_name}</div>
                  <div className="text-[11px] text-slate-600 mt-0.5">
                    {signOffApproved ? 'Approved' : (data.internal_review_status || 'Reviewed')}
                    {data.internal_review_at ? ` · ${formatStamp(data.internal_review_at)}` : ''}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 italic">
                    {data.internal_review_comments || (signOffApproved ? 'Approved without caveats.' : 'No comments.')}
                  </div>
                </div>
                {signOffApproved && (
                  <Icon name="checkCircle" className="w-5 h-5 text-emerald-600 shrink-0" />
                )}
              </div>
            ) : (
              <p className="text-[12px] text-slate-500">No internal sign-off recorded yet.</p>
            )}
            {data.internal_review_status !== 'Review Approved' && !isClosedStatus(data.current_status) && (
              <p className="text-[11px] font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
                Submission requires Review Approved sign-off.
              </p>
            )}
            <ReviewHistory reviews={data.reviews} />

            {isPrivilegedRole(currentUser) && (
              <div className="pt-2 border-t border-slate-200/80 flex flex-wrap gap-2">
                <select
                  value={reviewStatus}
                  onChange={(e) => setReviewStatus(e.target.value)}
                  className="bg-white border border-slate-200 rounded-lg p-1.5 text-xs text-slate-700 font-semibold"
                >
                  <option value="Review Approved">Review Approved</option>
                  <option value="Changes Requested">Changes Requested</option>
                  <option value="Pending Review">Pending Review</option>
                </select>
                <input
                  type="text"
                  placeholder="Review notes..."
                  value={reviewComments}
                  onChange={(e) => setReviewComments(e.target.value)}
                  className="flex-1 min-w-[8rem] bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs"
                />
                <button
                  onClick={handleInternalReviewSubmit}
                  className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold shadow-sm"
                >
                  Save sign-off
                </button>
              </div>
            )}
          </div>

          <RequiredDocumentsChecklist
            approvalId={data.id}
            checklist={data.checklist}
            documents={data.documents}
            showToast={showToast}
            onChanged={onWorkflowChanged}
          />

          {/* Attached documents */}
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <div className="flex items-center justify-between mb-2">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Documents ({data.documents?.length || 0})
              </div>
              {canModifyApproval(currentUser, data) && (
                <button
                  onClick={() => onUploadDoc(data)}
                  data-testid="drawer-upload-document"
                  className="text-[11px] text-brand-700 hover:text-brand-900 font-semibold flex items-center gap-1"
                >
                  <Icon name="plus" className="w-3.5 h-3.5" />
                  Upload
                </button>
              )}
            </div>

            <div className="space-y-1.5">
              {data.documents?.length === 0 ? (
                <div className="text-xs text-slate-400 py-1">No documents attached.</div>
              ) : (
                data.documents.map(doc => (
                  <div key={doc.id} className="py-2 flex items-center justify-between gap-2 text-xs border-b border-slate-100 last:border-0">
                    <div className="min-w-0 flex-1">
                      <div className={`${recordTitleClass} !text-[12px] truncate`}>{doc.title}</div>
                      <div className={`${recordProjectClass} truncate`}>
                        {doc.category} · {doc.verification_status}
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        onClick={() => onPreviewDoc(doc.id)}
                        className="text-[11px] font-semibold text-slate-600 hover:text-slate-900 px-1.5 py-0.5"
                        title="Preview"
                      >
                        Preview
                      </button>
                      <a
                        href={`/api/documents/${doc.id}/download`}
                        onClick={(e) => { e.preventDefault(); downloadDocument(doc.id, showToast); }}
                        className="text-[11px] font-semibold text-brand-700 hover:text-brand-900 px-1.5 py-0.5"
                        title="Download"
                      >
                        Download
                      </a>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          <DrawerCollapse
            title={`Audit history (${(data.activities || []).length})`}
            defaultOpen={false}
            testId="drawer-audit"
          >
            <div className="space-y-2">
              {(data.activities || []).length === 0 ? (
                <div className="text-xs text-slate-400">No activity recorded.</div>
              ) : data.activities.map((act, i) => (
                <div key={i} className="text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-slate-800">{act.user_name}</span>
                    <span className="text-[10px] text-slate-400 font-mono shrink-0">{formatStamp(act.created_at)}</span>
                  </div>
                  <div className="text-slate-600 mt-0.5">{act.details}</div>
                </div>
              ))}
            </div>
          </DrawerCollapse>

        </div>
      </div>
    </div>
  );
}

function DrawerCollapse({ title, defaultOpen = false, testId, children }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="bg-white rounded-xl border border-slate-200" data-testid={testId}>
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className="w-full px-4 py-2.5 flex items-center justify-between text-left"
        aria-expanded={open}
      >
        <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{title}</span>
        <Icon name="chevronRight" className={`w-3.5 h-3.5 text-slate-400 transition ${open ? 'rotate-90' : ''}`} />
      </button>
      {open && <div className="px-4 pb-3.5 pt-2.5 border-t border-slate-100">{children}</div>}
    </div>
  );
}

// ============================================================================
// 15. MODAL: STATUS TRANSITION MODAL (ServiceNow Style Workflow)
// ============================================================================
function StatusTransitionModal({ approval, currentUser, onClose, onSuccess }) {
  const [newStatus, setNewStatus] = useState(approval.current_status);
  const [remarks, setRemarks] = useState('');
  const [refNumber, setRefNumber] = useState(approval.reference_number || '');
  const [submissionDate, setSubmissionDate] = useState(approval.submission_date || '');
  const [officialDeadline, setOfficialDeadline] = useState(approval.official_deadline || '');
  const [validityExpiryDate, setValidityExpiryDate] = useState(approval.validity_expiry_date || '');
  const [certificateIssueDate, setCertificateIssueDate] = useState(approval.certificate_issue_date || '');
  const [leadPeriod, setLeadPeriod] = useState(
    approval.authority_lead_period != null ? String(approval.authority_lead_period) : String(DEFAULT_LEAD_PERIOD)
  );
  const [leadUnit, setLeadUnit] = useState(approval.authority_lead_unit || DEFAULT_LEAD_UNIT);
  const [loading, setLoading, loadingRef] = useLoadingFlag();
  const [formError, setFormError] = useState('');
  // What the server allows from the current status: which moves, what blocks them, what each needs.
  const [workflow, setWorkflow] = useState(null);
  const [workflowError, setWorkflowError] = useState('');

  const allStatuses = APPROVAL_STATUSES;
  const approving = newStatus === 'Approved';
  const recommendedDue = approving && validityExpiryDate
    ? recommendedRenewalDue(validityExpiryDate, leadPeriod, leadUnit)
    : '';

  useEffect(() => {
    let cancelled = false;
    apiGet(`/api/approvals/${approval.id}/workflow`)
      .then(data => {
        if (cancelled) return;
        setWorkflow(data);
        const firstOpen = (data.transitions || []).find(t => t.allowed && !t.blocked_reason) || (data.transitions || []).find(t => t.allowed);
        if (firstOpen) setNewStatus(firstOpen.status);
      })
      .catch(err => { if (!cancelled) setWorkflowError(err.message || 'Could not load the allowed workflow steps.'); });
    return () => { cancelled = true; };
  }, [approval.id]);

  const transitions = workflow ? workflow.transitions : null;
  const allowedStatuses = transitions ? transitions.filter(t => t.allowed).map(t => t.status) : allStatuses;
  const selected = transitions ? transitions.find(t => t.status === newStatus) : null;
  const needs = selected && selected.allowed ? (selected.requires || []) : [];
  const blockedReason = selected ? selected.blocked_reason : null;
  const nothingAllowed = !!transitions && allowedStatuses.length === 0;
  const isCurrent = newStatus === approval.current_status;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loadingRef.current) return; // duplicate submission
    if (isCurrent) { setFormError('Choose the status to move this approval to.'); return; }
    setFormError('');
    setLoading(true);
    try {
      const payload = {
        new_status: newStatus,
        remarks: remarks,
        user_name: currentUser.name,
        user_role: currentUser.role,
        reference_number: refNumber,
        submission_date: submissionDate,
        official_deadline: officialDeadline,
        validity_expiry_date: validityExpiryDate,
      };
      if (approving) {
        if (!certificateIssueDate || !validityExpiryDate || !leadPeriod) {
          setFormError('Certificate issue date, validity expiry and renewal lead period are required when approving.');
          setLoading(false);
          return;
        }
        payload.certificate_issue_date = certificateIssueDate;
        payload.authority_lead_period = Number(leadPeriod);
        payload.authority_lead_unit = leadUnit || DEFAULT_LEAD_UNIT;
        payload.renewal_due_date = recommendedDue || null;
      }
      const res = await fetch(`/api/approvals/${approval.id}/status`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        onSuccess();
      } else {
        setFormError(await errorMessage(res, 'Failed to update status'));
      }
    } catch (err) {
      console.error(err);
      setFormError('Error updating status. Check the connection and try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200" onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-5 py-4 bg-slate-800 text-white flex items-center justify-between">
          <div>
            <h3 className="font-bold text-sm">Update Approval Workflow Stage</h3>
            <p className="text-[11px] text-slate-300 font-mono">{approval.approval_code} - {approval.approval_type}</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">New Workflow Status *</label>
            <select
              value={newStatus}
              onChange={(e) => { setNewStatus(e.target.value); setFormError(''); }}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-semibold text-slate-900"
            >
              <option value={approval.current_status}>{approval.current_status} (current)</option>
              {allowedStatuses.filter(st => st !== approval.current_status).map(st => (
                <option key={st} value={st}>{st}</option>
              ))}
            </select>
            {workflowError && <p className="mt-1 text-[11px] text-amber-700">{workflowError} The server still checks every move.</p>}
            {nothingAllowed && (
              <p className="mt-1 text-[11px] text-slate-600">
                {approval.current_status === 'Expired'
                  ? 'An expired certificate is brought back by an approved renewal, not by changing the status.'
                  : `No further status changes are available from ${approval.current_status}.`}
              </p>
            )}
            {blockedReason && (
              <p className="mt-1.5 p-2 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-900" role="alert">
                {blockedReason}
              </p>
            )}
            {needs.length > 0 && !blockedReason && (
              <p className="mt-1.5 text-[11px] text-slate-600">
                Needed for {newStatus}: {needs.map(n => ({
                  remarks: 'remarks',
                  reference_number: "the authority's reference number",
                  validity_expiry_date: 'validity expiry date',
                  certificate_issue_date: 'certificate issue date',
                  authority_lead_period: 'renewal lead period',
                }[n] || n)).join(', ')}.
              </p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Application / Ref #{needs.includes('reference_number') || approving ? ' *' : ''}</label>
              <input
                type="text"
                placeholder="e.g. TS-FIRE-2026-NOC-8912"
                value={refNumber}
                onChange={(e) => setRefNumber(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Submission Date</label>
              <input
                type="date"
                value={submissionDate}
                onChange={(e) => setSubmissionDate(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Official Submission Deadline</label>
              <input
                type="date"
                value={officialDeadline}
                onChange={(e) => setOfficialDeadline(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
              />
            </div>
            {!approving && (
              <div>
                <label className="block font-bold text-slate-700 mb-1">Validity Expiry Date</label>
                <input
                  type="date"
                  value={validityExpiryDate}
                  onChange={(e) => setValidityExpiryDate(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
                  disabled
                  title="Set when marking Approved"
                />
                <p className="text-[10px] text-slate-500 mt-1">Collected when status becomes Approved.</p>
              </div>
            )}
          </div>

          {approving && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3.5 space-y-3" data-testid="approve-renewal-setup">
              <div>
                <h4 className="text-[12px] font-bold text-emerald-950">Start renewal tracking</h4>
                <p className="text-[11px] text-emerald-900/80 mt-0.5">
                  Enter the certificate dates. Renewal due date is calculated from expiry minus the lead period.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Certificate issue date *</label>
                  <input
                    type="date"
                    required
                    value={certificateIssueDate}
                    onChange={(e) => setCertificateIssueDate(e.target.value)}
                    className="w-full bg-white border border-slate-200 rounded-lg p-2"
                  />
                </div>
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Validity expiry date *</label>
                  <input
                    type="date"
                    required
                    value={validityExpiryDate}
                    onChange={(e) => setValidityExpiryDate(e.target.value)}
                    className="w-full bg-white border border-slate-200 rounded-lg p-2"
                  />
                </div>
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Renewal lead period *</label>
                  <input
                    type="number"
                    min="1"
                    required
                    value={leadPeriod}
                    onChange={(e) => setLeadPeriod(e.target.value)}
                    className="w-full bg-white border border-slate-200 rounded-lg p-2 font-mono"
                  />
                </div>
                <div>
                  <label className="block font-bold text-slate-700 mb-1">Lead unit</label>
                  <select
                    value={leadUnit}
                    onChange={(e) => setLeadUnit(e.target.value)}
                    className="w-full bg-white border border-slate-200 rounded-lg p-2"
                  >
                    <option value="days">Days</option>
                    <option value="months">Months</option>
                  </select>
                </div>
              </div>
              {recommendedDue && (
                <p className="text-[11px] text-emerald-900">
                  Recommended renewal due: <strong>{displayDate(recommendedDue)}</strong>
                  {' '}({leadPeriodLabel(leadPeriod, leadUnit)} before expiry)
                </p>
              )}
            </div>
          )}

          <div>
            <label className="block font-bold text-slate-700 mb-1">
              Progress Remarks / Authority Feedback <span className="text-slate-400 font-normal">(Required for audit log)</span>
            </label>
            <textarea
              required
              rows={3}
              placeholder="Detail reasons for status change, authority shortfall notes, or meeting minutes..."
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2 font-sans"
            ></textarea>
          </div>

          {formError && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-medium" role="alert">
              {formError}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading || !!blockedReason || nothingAllowed}
              className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded-lg font-bold shadow transition disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {loading ? 'Saving...' : 'Update status'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 16. MODAL: REASSIGN APPROVAL (ServiceNow Style)
// ============================================================================
function ReassignModal({ approval, users, currentUser, onClose, onSuccess }) {
  const initialIds = (approval.assigned_to_ids && approval.assigned_to_ids.length)
    ? approval.assigned_to_ids.map(String)
    : (approval.assigned_to_id ? [String(approval.assigned_to_id)] : []);
  const [assignedIds, setAssignedIds] = useState(initialIds);
  const [remarks, setRemarks] = useState('');
  const [loading, setLoading, loadingRef] = useLoadingFlag();
  const caseWorkers = users.filter(u => CASE_WORKER_ROLES.includes(u.role) && u.active !== 0);

  const toggleId = (id) => {
    const key = String(id);
    setAssignedIds(prev => prev.includes(key) ? prev.filter(x => x !== key) : [...prev, key]);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loadingRef.current) return;
    setLoading(true);
    try {
      const res = await fetch(`/api/approvals/${approval.id}/assign`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          assigned_to_ids: assignedIds.map(Number),
          assigned_by_name: currentUser.name,
          user_name: currentUser.name,
          user_role: currentUser.role,
          remarks: remarks
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        alert(await errorMessage(res, 'Failed to reassign'));
      }
    } catch (err) {
      console.error(err);
      alert('Error reassigning approval');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-xl shadow-2xl max-w-md w-full overflow-hidden border border-slate-200" onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-5 py-4 bg-slate-800 text-white flex items-center justify-between">
          <h3 className="font-bold text-sm">Assign / Reassign Approval Case</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">Assigned people (select one or more)</label>
            <div className="max-h-40 overflow-y-auto border border-slate-200 rounded-lg divide-y divide-slate-100 bg-slate-50" data-testid="multi-assignee-list">
              {caseWorkers.map(u => (
                <label key={u.id} className="flex items-center gap-2 px-2.5 py-1.5 hover:bg-white cursor-pointer">
                  <input type="checkbox" checked={assignedIds.includes(String(u.id))} onChange={() => toggleId(u.id)} />
                  <span className="font-medium text-slate-800">{u.name}</span>
                  <span className="text-slate-400">({u.role})</span>
                </label>
              ))}
            </div>
            <p className="mt-1 text-[11px] text-slate-500">Validity reminder emails go to everyone selected here.</p>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Assignment Instructions / SLA</label>
            <textarea
              rows={3}
              placeholder="Specific directives, authority contact person, or urgency deadline notes..."
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
            ></textarea>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded-lg font-bold shadow"
            >
              {loading ? 'Assigning...' : 'Confirm Assignment'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 17. MODAL: CREATE NEW PROJECT
// ============================================================================
const PROJECT_CODE_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._/ \-]{1,39}$/;
const PROJECT_STAGES = ['Planning', 'Statutory Clearance', 'Under Construction', 'Finishing Stage', 'Handover'];

// One labelled form row: marks required fields and shows that field's error under it.
function ProjectField({ label, required, error, htmlFor, children }) {
  return (
    <div>
      <label htmlFor={htmlFor} className="block font-bold text-slate-700 mb-1">
        {label}{required && <span className="text-rose-600" title="Required"> *</span>}
      </label>
      {children}
      {error && <p className="mt-1 text-[11px] font-medium text-rose-600" role="alert" data-testid={`error-${htmlFor}`}>{error}</p>}
    </div>
  );
}

const PROJECT_TYPES = ['Residential High-Rise', 'Commercial Tech Park', 'Luxury Villa Community',
  'Mixed-Use Retail & Corporate', 'Integrated Township'];
const EDITABLE_PROJECT_FIELDS = ['name', 'location', 'project_manager', 'status', 'project_type', 'rera_number',
  'total_builtup_area', 'start_date', 'estimated_completion', 'description'];

// Registers a new project, or (when `project` is given) edits that project. Editing is for
// Legal Manager; the project code is fixed once registered.
function CreateProjectModal({ onClose, onSuccess, onDeleted, currentUser, project = null }) {
  const editing = !!project;
  const [formData, setFormData] = useState(() => editing ? {
    code: project.code || '',
    name: project.name || '',
    location: project.location || '',
    project_manager: project.project_manager || '',
    start_date: project.start_date || '',
    estimated_completion: project.estimated_completion || '',
    status: project.status || 'Statutory Clearance',
    rera_number: project.rera_number || '',
    project_type: project.project_type || 'Residential High-Rise',
    total_builtup_area: project.total_builtup_area || '',
    description: project.description || ''
  } : {
    code: '',
    name: '',
    location: '',
    project_manager: '',
    start_date: appToday,
    estimated_completion: '',
    status: 'Statutory Clearance',
    rera_number: '',
    project_type: 'Residential High-Rise',
    total_builtup_area: '',
    description: ''
  });
  // Only the cities this manager is assigned to; the project is visible only in its city.
  const cityChoices = cityOptionsFor(currentUser).filter(o => o.code !== 'ALL');
  const [city, setCity] = useState(() => {
    const codes = cityChoices.map(o => o.code);
    if (editing && codes.includes(project.city_group)) return project.city_group;
    if (activeCityScope && codes.includes(activeCityScope)) return activeCityScope;
    return codes[0] || '';
  });
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [loading, setLoading, loadingRef] = useLoadingFlag();
  const [deleting, setDeleting] = useState(false);
  const [coverUrl, setCoverUrl] = useState(() => (editing && project.cover_url) || null);
  const [coverBusy, setCoverBusy] = useState(false);
  const formRef = useRef(null);
  const coverInputRef = useRef(null);

  const setField = (field, value) => {
    setFormData(prev => ({ ...prev, [field]: value }));
    // Editing a field clears its message; the rest stay until the next submit.
    setErrors(prev => (prev[field] ? { ...prev, [field]: undefined } : prev));
  };

  const uploadCover = async (file) => {
    if (!editing || !project?.id || !file || coverBusy) return;
    if (!/^image\/(jpeg|png)$/i.test(file.type) && !/\.(jpe?g|png)$/i.test(file.name || '')) {
      setFormError('Cover photo must be a JPEG or PNG image.');
      return;
    }
    setCoverBusy(true);
    setFormError('');
    try {
      const body = new FormData();
      body.append('file', file);
      const res = await fetch(`/api/projects/${project.id}/cover`, { method: 'POST', body });
      if (!res.ok) {
        setFormError(await errorMessage(res, 'Could not upload the cover photo'));
        return;
      }
      const data = await res.json();
      setCoverUrl(data.cover_url ? `${data.cover_url}?t=${Date.now()}` : null);
      if (onSuccess) onSuccess();
    } catch (err) {
      console.error(err);
      setFormError('Could not upload the cover photo. Check the connection and try again.');
    } finally {
      setCoverBusy(false);
    }
  };

  const clearCover = async () => {
    if (!editing || !project?.id || coverBusy) return;
    setCoverBusy(true);
    setFormError('');
    try {
      const res = await fetch(`/api/projects/${project.id}/cover`, { method: 'DELETE' });
      if (!res.ok) {
        setFormError(await errorMessage(res, 'Could not remove the cover photo'));
        return;
      }
      setCoverUrl(null);
      if (onSuccess) onSuccess();
    } catch (err) {
      console.error(err);
      setFormError('Could not remove the cover photo.');
    } finally {
      setCoverBusy(false);
    }
  };

  // The same rules the server applies, so most mistakes are caught before sending anything.
  const validate = (v) => {
    const e = {};
    const need = (field, label) => { if (!v[field].trim()) e[field] = `${label} is required.`; };
    need('code', 'Project code');
    need('name', 'Project name');
    need('location', 'Project location');
    need('project_manager', 'Project manager');
    if (!city) e.city = 'You are not assigned to any city, so you cannot register a project.';
    if (v.code.trim() && !PROJECT_CODE_PATTERN.test(v.code.trim())) {
      e.code = 'Project code must be 2-40 characters: letters, numbers, spaces and . _ / - only.';
    }
    if (!v.start_date) e.start_date = 'Start date is required.';
    if (v.start_date && v.estimated_completion && v.estimated_completion < v.start_date) {
      e.estimated_completion = 'Estimated completion cannot be before the start date.';
    }
    return e;
  };

  const showErrors = (fieldErrors, summary) => {
    setErrors(fieldErrors);
    setFormError(summary);
    const first = Object.keys(fieldErrors).find(k => fieldErrors[k]);
    if (first && formRef.current) {
      const el = formRef.current.querySelector(`#project-${first}`);
      if (el) { el.scrollIntoView({ block: 'center' }); el.focus(); }
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loadingRef.current) return; // duplicate submission
    const found = validate(formData);
    if (Object.keys(found).length > 0) {
      showErrors(found, 'Please correct the highlighted fields.');
      return;
    }
    setFormError('');
    setLoading(true);
    try {
      const payload = {
        ...formData,
        code: formData.code.trim(),
        name: formData.name.trim(),
        location: formData.location.trim(),
        project_manager: formData.project_manager.trim(),
        estimated_completion: blankToNull(formData.estimated_completion),
        city,
      };
      let sendBody = payload;
      if (editing) {
        // Only the editable fields are sent; the server rejects anything else (including a new code).
        sendBody = { city };
        EDITABLE_PROJECT_FIELDS.forEach(field => { sendBody[field] = payload[field]; });
      }
      const res = await fetch(editing ? `/api/projects/${project.id}` : '/api/projects', {
        method: editing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(sendBody)
      });
      if (res.ok) {
        const result = await readJson(res);
        onSuccess(result && result.project ? result.project : null, result);
        return;
      }
      if (res.status === 401) return; // the session gate takes over and shows the sign-in page
      const body = await readJson(res);
      const fieldErrors = (body && body.field_errors) || {};
      if (res.status === 403) {
        setFormError((body && body.error) || 'You do not have permission to register projects.');
      } else if (Object.keys(fieldErrors).length > 0) {
        showErrors(fieldErrors, (body && body.error) || 'Please correct the highlighted fields.');
      } else {
        setFormError((body && body.error) || `The project could not be saved (HTTP ${res.status}).`);
      }
    } catch (err) {
      console.error(err);
      setFormError('Could not reach the server. Check that the application is running, then try again.');
    } finally {
      setLoading(false);
    }
  };

  const inputClass = (field, extra = '') =>
    `w-full bg-slate-50 border rounded p-2 ${extra} ${errors[field] ? 'border-rose-400 bg-rose-50/40' : 'border-slate-200'}`;

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-xl shadow-2xl max-w-xl w-full overflow-hidden border border-slate-200 flex flex-col max-h-[92vh]" onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-5 py-4 bg-slate-800 text-white flex items-center justify-between flex-shrink-0">
          <h3 className="font-bold text-sm">{editing ? `Edit Project: ${project.name}` : 'Register New Construction Project'}</h3>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white" aria-label="Close">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form ref={formRef} onSubmit={handleSubmit} noValidate className="flex flex-col min-h-0 text-xs">
          <div className="p-5 space-y-3 overflow-y-auto min-h-0">
            <p className="text-[11px] text-slate-500"><span className="text-rose-600 font-bold">*</span> Required field</p>

            {formError && (
              <div role="alert" data-testid="project-form-error" className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 font-medium">
                {formError}
              </div>
            )}

            {editing && (
              <div className="rounded-xl border border-slate-200 overflow-hidden bg-slate-50" data-testid="project-cover-editor">
                <div
                  className="h-28 bg-gradient-to-br from-slate-700 to-slate-900"
                  style={coverUrl ? {
                    backgroundImage: `linear-gradient(180deg, rgba(15,23,42,0.2), rgba(15,23,42,0.65)), url('${coverUrl}')`,
                    backgroundSize: 'cover',
                    backgroundPosition: 'center',
                  } : undefined}
                />
                <div className="px-3 py-2.5 flex flex-wrap items-center gap-2 justify-between">
                  <div className="text-[11px] text-slate-600 font-medium">
                    Directory cover photo — helps people recognise the project at a glance.
                  </div>
                  <div className="flex items-center gap-2">
                    <input
                      ref={coverInputRef}
                      type="file"
                      accept="image/jpeg,image/png,.jpg,.jpeg,.png"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files && e.target.files[0];
                        if (f) uploadCover(f);
                        e.target.value = '';
                      }}
                    />
                    <button
                      type="button"
                      disabled={coverBusy}
                      onClick={() => coverInputRef.current && coverInputRef.current.click()}
                      className="px-2.5 py-1 rounded-lg text-[11px] font-bold bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50"
                    >
                      {coverBusy ? 'Saving…' : (coverUrl ? 'Change photo' : 'Add photo')}
                    </button>
                    {coverUrl && (
                      <button
                        type="button"
                        disabled={coverBusy}
                        onClick={clearCover}
                        className="px-2.5 py-1 rounded-lg text-[11px] font-semibold text-slate-600 border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-50"
                      >
                        Remove
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3">
              <ProjectField label="Project Code" required htmlFor="project-code" error={errors.code}>
                <input
                  id="project-code"
                  type="text"
                  placeholder="e.g. PRJ-HYD-006"
                  value={formData.code}
                  onChange={(e) => setField('code', e.target.value)}
                  readOnly={editing}
                  title={editing ? 'The project code cannot be changed once registered' : undefined}
                  className={inputClass('code', 'font-mono font-bold') + (editing ? ' bg-slate-100 text-slate-500 cursor-not-allowed' : '')}
                />
              </ProjectField>
              <ProjectField label="Project Name" required htmlFor="project-name" error={errors.name}>
                <input
                  id="project-name"
                  type="text"
                  placeholder="e.g. My Home Project Name"
                  value={formData.name}
                  onChange={(e) => setField('name', e.target.value)}
                  className={inputClass('name', 'font-bold')}
                />
              </ProjectField>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <ProjectField label="Project Location" required htmlFor="project-location" error={errors.location}>
                <input
                  id="project-location"
                  type="text"
                  placeholder="e.g. Locality, Hyderabad"
                  value={formData.location}
                  onChange={(e) => setField('location', e.target.value)}
                  className={inputClass('location')}
                />
              </ProjectField>
              <ProjectField label="City" required htmlFor="project-city" error={errors.city}>
                <select
                  id="project-city"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className={inputClass('city')}
                  data-testid="project-city"
                >
                  {cityChoices.map(o => <option key={o.code} value={o.code}>{o.label}</option>)}
                </select>
              </ProjectField>
              <ProjectField label="Project Manager" required htmlFor="project-project_manager" error={errors.project_manager}>
                <input
                  id="project-project_manager"
                  type="text"
                  placeholder="e.g. Anand Mahindra"
                  value={formData.project_manager}
                  onChange={(e) => setField('project_manager', e.target.value)}
                  className={inputClass('project_manager')}
                />
              </ProjectField>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <ProjectField label="Project Stage" required htmlFor="project-status" error={errors.status}>
                <select
                  id="project-status"
                  value={formData.status}
                  onChange={(e) => setField('status', e.target.value)}
                  className={inputClass('status', 'font-semibold')}
                >
                  {PROJECT_STAGES.map(s => <option key={s} value={s}>{s}</option>)}
                </select>
              </ProjectField>
              <ProjectField label="Project Type" htmlFor="project-project_type" error={errors.project_type}>
                <select
                  id="project-project_type"
                  value={formData.project_type}
                  onChange={(e) => setField('project_type', e.target.value)}
                  className={inputClass('project_type', 'font-semibold')}
                >
                  {(PROJECT_TYPES.includes(formData.project_type) ? PROJECT_TYPES : [formData.project_type, ...PROJECT_TYPES])
                    .map(t => <option key={t} value={t}>{t}</option>)}
                </select>
              </ProjectField>
            </div>
            {PROJECT_STAGE_INFO[formData.status] && (
              <p className="text-[11px] text-slate-600 bg-slate-50 border border-slate-200 rounded p-2" data-testid="stage-meaning">
                <strong className="text-slate-800">{formData.status}:</strong> {PROJECT_STAGE_INFO[formData.status]}
              </p>
            )}

            <div className="grid grid-cols-2 gap-3">
              <ProjectField label="RERA Registration #" htmlFor="project-rera_number" error={errors.rera_number}>
                <input
                  id="project-rera_number"
                  type="text"
                  placeholder="e.g. P02400009981"
                  value={formData.rera_number}
                  onChange={(e) => setField('rera_number', e.target.value)}
                  className={inputClass('rera_number', 'font-mono')}
                />
              </ProjectField>
              <ProjectField label="Built-Up Area" htmlFor="project-total_builtup_area" error={errors.total_builtup_area}>
                <input
                  id="project-total_builtup_area"
                  type="text"
                  placeholder="e.g. 2.10 Million Sq.Ft"
                  value={formData.total_builtup_area}
                  onChange={(e) => setField('total_builtup_area', e.target.value)}
                  className={inputClass('total_builtup_area')}
                />
              </ProjectField>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <ProjectField label="Start Date" required htmlFor="project-start_date" error={errors.start_date}>
                <input
                  id="project-start_date"
                  type="date"
                  value={formData.start_date}
                  onChange={(e) => setField('start_date', e.target.value)}
                  className={inputClass('start_date')}
                />
              </ProjectField>
              <ProjectField label="Estimated Completion" htmlFor="project-estimated_completion" error={errors.estimated_completion}>
                <input
                  id="project-estimated_completion"
                  type="date"
                  value={formData.estimated_completion}
                  onChange={(e) => setField('estimated_completion', e.target.value)}
                  className={inputClass('estimated_completion')}
                />
              </ProjectField>
            </div>

            <ProjectField label="Project Description & Scope" htmlFor="project-description" error={errors.description}>
              <textarea
                id="project-description"
                rows={2}
                placeholder="Overview of towers, floors, amenities, survey numbers..."
                value={formData.description}
                onChange={(e) => setField('description', e.target.value)}
                className={inputClass('description')}
              ></textarea>
            </ProjectField>
          </div>

          <div className="flex items-center justify-between gap-2 px-5 py-3 border-t border-slate-100 bg-white flex-shrink-0">
            <div>
              {editing && isPrivilegedRole(currentUser) && (
                <button
                  type="button"
                  disabled={loading || deleting}
                  data-testid="delete-project"
                  onClick={async () => {
                    const name = project.name || project.code || 'this project';
                    const ok = window.confirm(
                      `Delete project "${name}"?\n\nThis permanently removes the project and all of its approvals and documents. This cannot be undone.`
                    );
                    if (!ok) return;
                    setDeleting(true);
                    setFormError('');
                    try {
                      const result = await sendJson(`/api/projects/${project.id}`, 'DELETE', {});
                      if (!result.ok) {
                        setFormError(result.error || 'The project could not be deleted.');
                        return;
                      }
                      if (onDeleted) onDeleted(project);
                      else onClose();
                    } finally {
                      setDeleting(false);
                    }
                  }}
                  className="px-3 py-1.5 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 rounded font-semibold disabled:opacity-60"
                >
                  {deleting ? 'Deleting…' : 'Delete project'}
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={loading || deleting}
                className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white rounded font-bold shadow"
              >
                {editing ? (loading ? 'Saving...' : 'Save Changes') : (loading ? 'Creating...' : 'Register Project')}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 18. MODAL: CREATE STATUTORY APPROVAL REQUEST (Core Module)
// ============================================================================
function CreateApprovalModal({ projects, authorities, users, defaultProjectId, startCustom = false, currentUser, onClose, onSuccess }) {
  // API already returns the seven canonical authorities; keep a defensive filter.
  const authorityChoices = authorities.filter(a => a.canonical !== false);
  const catalogTypes = [
    { type: 'NOC for Height Clearance', code: 'AAI', short: 'AAI' },
    { type: 'Irrigation Approval', code: 'IRRIGATION', short: 'Irrigation & CAD' },
    { type: 'SEIAA Approval', code: 'SEIAA', short: 'SEIAA' },
    { type: 'Fire NOC', code: 'FIRE', short: 'Fire Services' },
    { type: 'Building Permit', code: 'HMDA', short: 'HMDA' },
    { type: 'RERA Registration', code: 'TG_RERA', short: 'TG RERA' },
    { type: 'Consent for Establishment (Expansion)', code: 'TSPCB', short: 'TSPCB' },
  ];
  const [formData, setFormData] = useState({
    project_id: defaultProjectId || (projects[0]?.id || ''),
    authority_id: authorityChoices[0]?.id || '',
    approval_type: catalogTypes[0].type,
    reference_number: '',
    submission_date: '',
    current_status: 'Documents Pending',
    assigned_to_ids: currentUser.role === 'Legal Executive' ? [String(currentUser.id)] : [],
    official_deadline: '',
    validity_expiry_date: '',
    renewal_required: false,
    renewal_due_date: '',
    authority_lead_period: String(DEFAULT_LEAD_PERIOD),
    authority_lead_unit: DEFAULT_LEAD_UNIT,
    priority: 'Auto',
    remarks: '',
    fee_amount: '',
    challan_number: ''
  });
  const [dueManual, setDueManual] = useState(false);
  const [showExtras, setShowExtras] = useState(false);
  const [isCustom, setIsCustom] = useState(startCustom);
  const [customType, setCustomType] = useState('');
  // A catalog authority id, or 'other' to type any issuing body.
  const [customAuthorityChoice, setCustomAuthorityChoice] = useState('other');
  const [customAuthorityName, setCustomAuthorityName] = useState('');
  const [customSuggestions, setCustomSuggestions] = useState({ types: [], authorities: [] });
  const [customError, setCustomError] = useState('');
  const customTypeRef = useRef(null);

  useEffect(() => {
    if (!isCustom || customSuggestions.loaded) return;
    let cancelled = false;
    fetch('/api/approvals?custom=1')
      .then(r => (r.ok ? r.json() : []))
      .then(rows => {
        if (cancelled || !Array.isArray(rows)) return;
        const uniq = (vals) => [...new Set(vals.map(v => (v || '').trim()).filter(Boolean))].sort();
        setCustomSuggestions({
          loaded: true,
          types: uniq(rows.map(r => r.approval_type)),
          authorities: uniq(rows.filter(r => r.authority_code === 'CUSTOM').map(r => r.authority_name)),
        });
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [isCustom]);
  const [documentFile, setDocumentFile] = useState(null);
  const [documentTitle, setDocumentTitle] = useState('');
  const [formError, setFormError] = useState('');

  const applyRenewalDates = (patch) => {
    setFormData(f => {
      const next = { ...f, ...patch };
      if (!dueManual && next.renewal_required && next.validity_expiry_date) {
        next.renewal_due_date = recommendedRenewalDue(
          next.validity_expiry_date, next.authority_lead_period, next.authority_lead_unit);
      }
      return next;
    });
  };
  const [loading, setLoading, loadingRef] = useLoadingFlag();
  const caseWorkers = users.filter(u => CASE_WORKER_ROLES.includes(u.role) && u.active !== 0);
  const selectedCatalog = catalogTypes.find(c => c.type === formData.approval_type) || catalogTypes[0];
  const selectedAuthority = authorityChoices.find(a => String(a.id) === String(formData.authority_id))
    || authorities.find(a => a.code === selectedCatalog.code);
  const fieldCls = 'w-full bg-white border border-slate-200 rounded-lg px-3 py-2 text-[13px] text-slate-800 focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-400';
  const labelCls = 'block text-[11px] font-semibold text-slate-600 mb-1';
  const StepBadge = ({ n }) => (
    <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-brand-600 text-white text-[10px] font-bold shrink-0">{n}</span>
  );

  const pickCatalog = (type, code) => {
    const auth = authorityChoices.find(a => a.code === code) || authorities.find(a => a.code === code);
    setIsCustom(false);
    setFormData(f => ({ ...f, approval_type: type, authority_id: auth ? auth.id : f.authority_id }));
  };
  const pickCustom = () => {
    setIsCustom(true);
    setTimeout(() => customTypeRef.current && customTypeRef.current.focus(), 0);
  };
  const customUsesOther = customAuthorityChoice === 'other';
  const customAuthority = !customUsesOther
    ? authorityChoices.find(a => String(a.id) === String(customAuthorityChoice))
    : null;
  const customAuthorityLabel = customUsesOther
    ? customAuthorityName.trim()
    : (customAuthority && (customAuthority.short_name || customAuthority.name)) || '';

  const toggleAssignee = (id) => {
    const key = String(id);
    setFormData(f => ({
      ...f,
      assigned_to_ids: f.assigned_to_ids.includes(key)
        ? f.assigned_to_ids.filter(x => x !== key)
        : [...f.assigned_to_ids, key],
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loadingRef.current) return;
    const customName = customType.trim().replace(/\s+/g, ' ');
    if (isCustom) {
      if (customName.length < 3) {
        setCustomError('Enter the custom approval name (at least 3 characters).');
        customTypeRef.current && customTypeRef.current.focus();
        return;
      }
      if (!customAuthorityLabel) {
        setCustomError('Choose the issuing authority or type its name.');
        return;
      }
    }
    setCustomError('');
    if (!documentFile) {
      setFormError('Attach a supporting document — uploads are required for every new approval.');
      return;
    }
    setFormError('');
    setLoading(true);
    try {
      // Always create in prep status; Ready for Submission is applied after the file uploads.
      const createStatus = formData.current_status === 'Ready for Submission'
        ? 'Documents Pending'
        : formData.current_status;
      const res = await fetch('/api/approvals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...formData,
          current_status: createStatus,
          project_id: Number(formData.project_id),
          ...(isCustom
            ? {
                is_custom: true,
                approval_type: customName,
                authority_id: customUsesOther ? null : Number(customAuthorityChoice),
                custom_authority_name: customUsesOther ? customAuthorityLabel : null,
              }
            : { authority_id: Number(formData.authority_id) }),
          assigned_to_ids: formData.assigned_to_ids.map(Number),
          reference_number: blankToNull(formData.reference_number),
          submission_date: blankToNull(formData.submission_date),
          official_deadline: blankToNull(formData.official_deadline),
          validity_expiry_date: null,
          renewal_required: false,
          renewal_due_date: null,
          authority_lead_period: null,
          authority_lead_unit: DEFAULT_LEAD_UNIT,
          challan_number: blankToNull(formData.challan_number),
          created_by_user: currentUser.name,
          created_by_role: currentUser.role
        })
      });
      if (!res.ok) {
        alert(await errorMessage(res, 'Failed to create approval request'));
        return;
      }
      const created = await res.json();
      const approvalId = created.id;
      const fd = new FormData();
      fd.append('file', documentFile);
      fd.append('project_id', String(formData.project_id));
      fd.append('approval_id', String(approvalId));
      fd.append('title', (documentTitle || documentFile.name || (isCustom ? customName : formData.approval_type)).trim());
      fd.append('category', 'Supporting Documents');
      fd.append(
        'authority_name',
        isCustom
          ? customAuthorityLabel
          : (selectedAuthority && (selectedAuthority.short_name || selectedAuthority.name)) || selectedCatalog.short || ''
      );
      fd.append('version', 'v1.0');
      fd.append('uploaded_by', currentUser.name);
      fd.append('uploaded_by_role', currentUser.role);
      const up = await fetch('/api/documents', { method: 'POST', body: fd });
      if (!up.ok) {
        alert(await errorMessage(up, 'Approval was created, but the document upload failed. Upload it from the approval.'));
        onSuccess();
        return;
      }
      if (formData.current_status === 'Ready for Submission') {
        const move = await fetch(`/api/approvals/${approvalId}/status`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ current_status: 'Ready for Submission' }),
        });
        if (!move.ok) {
          // Document is on file; leave as Documents Pending if Ready is still blocked.
          console.warn('Could not move to Ready for Submission after upload', await move.text());
        }
      }
      onSuccess();
    } catch (err) {
      console.error(err);
      alert('Error creating approval request');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-2xl shadow-2xl max-w-xl w-full overflow-hidden border border-slate-200 flex flex-col max-h-[90vh]" onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-5 py-3.5 bg-gradient-to-r from-slate-800 to-slate-700 text-white flex items-start justify-between gap-3 shrink-0">
          <div>
            <h3 className="text-[15px] font-bold tracking-tight">Add approval</h3>
            <p className="text-[11px] text-white/75 mt-0.5">Project, clearance, document, dates, then owner.</p>
          </div>
          <button type="button" onClick={onClose} className="text-white/70 hover:text-white p-0.5" aria-label="Close">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col min-h-0 flex-1">
          <div className="px-4 py-4 space-y-3.5 overflow-y-auto text-[13px] bg-slate-50/60">
            {/* 1. Project */}
            <section className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="flex items-center gap-2 mb-2.5">
                <StepBadge n={1} />
                <h4 className="text-[12px] font-bold text-slate-900">Which project?</h4>
              </div>
              <select
                required
                value={formData.project_id}
                onChange={(e) => setFormData({ ...formData, project_id: e.target.value })}
                className={`${fieldCls} font-semibold`}
              >
                {projects.map(p => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </section>

            {/* 2. Authority */}
            <section className="rounded-xl border border-brand-100 bg-white p-3.5 shadow-sm ring-1 ring-brand-50">
              <div className="flex items-center gap-2 mb-2.5">
                <StepBadge n={2} />
                <div className="min-w-0">
                  <h4 className="text-[12px] font-bold text-slate-900">Which authority?</h4>
                  <p className="text-[10px] text-slate-500">Pick a listed clearance, or add a custom approval</p>
                </div>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2" data-testid="catalog-approval-type">
                {catalogTypes.map(c => {
                  const selected = !isCustom && formData.approval_type === c.type;
                  return (
                    <button
                      key={c.type}
                      type="button"
                      onClick={() => pickCatalog(c.type, c.code)}
                      title={`${c.short} — ${c.type}`}
                      className={`flex items-center gap-2 px-2.5 py-2.5 rounded-xl border text-left transition ${
                        selected
                          ? 'border-brand-500 bg-brand-50 shadow-md ring-2 ring-brand-400/40'
                          : 'border-slate-200 bg-slate-50 hover:bg-white hover:border-brand-200'
                      }`}
                    >
                      <AuthorityMark code={c.code} name={c.short} className="w-10 h-10" />
                      <span className={`text-[12px] leading-snug ${selected ? 'font-bold text-brand-900' : 'font-semibold text-slate-700'}`}>
                        {c.short}
                      </span>
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={pickCustom}
                  data-testid="custom-approval-tile"
                  title="Add an approval that is not in the list"
                  className={`flex items-center gap-2 px-2.5 py-2.5 rounded-xl border border-dashed text-left transition ${
                    isCustom
                      ? 'border-violet-500 bg-violet-50 shadow-md ring-2 ring-violet-400/40'
                      : 'border-violet-300 bg-white hover:bg-violet-50/60 hover:border-violet-400'
                  }`}
                >
                  <span className="inline-flex items-center justify-center w-10 h-10 rounded-full bg-violet-100 text-violet-700 ring-1 ring-violet-200 shrink-0">
                    <Icon name="plus" className="w-5 h-5" />
                  </span>
                  <span className={`text-[12px] leading-snug ${isCustom ? 'font-bold text-violet-900' : 'font-semibold text-violet-800'}`}>
                    Custom approval
                  </span>
                </button>
              </div>
              {isCustom && (
                <div className="mt-3 rounded-xl border border-violet-200 bg-violet-50/50 p-3 space-y-3" data-testid="custom-approval-fields">
                  <div>
                    <label className={labelCls} htmlFor="custom-approval-type">Approval name *</label>
                    <input
                      id="custom-approval-type"
                      ref={customTypeRef}
                      type="text"
                      maxLength={150}
                      list="custom-approval-type-options"
                      value={customType}
                      onChange={(e) => { setCustomType(e.target.value); setCustomError(''); }}
                      placeholder="e.g. Lift Installation Licence, Tree Felling Permission"
                      className={fieldCls}
                      data-testid="custom-approval-type"
                    />
                    <datalist id="custom-approval-type-options">
                      {customSuggestions.types.map(t => <option key={t} value={t} />)}
                    </datalist>
                  </div>
                  <div>
                    <label className={labelCls} htmlFor="custom-approval-authority">Issuing authority *</label>
                    <select
                      id="custom-approval-authority"
                      value={customAuthorityChoice}
                      onChange={(e) => setCustomAuthorityChoice(e.target.value)}
                      className={fieldCls}
                      data-testid="custom-approval-authority"
                    >
                      <option value="other">Other authority (type the name)</option>
                      {authorityChoices.map(a => (
                        <option key={a.id} value={a.id}>{a.short_name || a.name}</option>
                      ))}
                    </select>
                    {customUsesOther && (
                      <>
                        <input
                          type="text"
                          maxLength={150}
                          list="custom-authority-options"
                          value={customAuthorityName}
                          onChange={(e) => { setCustomAuthorityName(e.target.value); setCustomError(''); }}
                          placeholder="e.g. GHMC, Electricity Board, Forest Department"
                          className={`${fieldCls} mt-2`}
                          data-testid="custom-authority-name"
                        />
                        <datalist id="custom-authority-options">
                          {customSuggestions.authorities.map(t => <option key={t} value={t} />)}
                        </datalist>
                      </>
                    )}
                  </div>
                  {(customType.trim() || customAuthorityLabel) && (
                    <div className="flex items-center gap-2.5 rounded-lg bg-white border border-violet-100 px-3 py-2">
                      <AuthorityMark
                        code={customUsesOther ? 'CUSTOM' : customAuthority?.code}
                        name={customAuthorityLabel || 'Custom'}
                        className="w-10 h-10"
                      />
                      <div className="min-w-0">
                        <div className="text-[12px] font-bold text-slate-900 truncate">{customAuthorityLabel || 'Authority not set'}</div>
                        <div className="text-[11px] text-slate-600 truncate">{customType.trim() || 'Approval name not set'}</div>
                      </div>
                      <span className="ml-auto text-[10px] font-bold uppercase tracking-wide text-violet-700 bg-violet-100 rounded-full px-2 py-0.5">Custom</span>
                    </div>
                  )}
                  {customError && (
                    <p className="text-[11px] text-rose-700 font-semibold" role="alert">{customError}</p>
                  )}
                </div>
              )}
              {!isCustom && selectedCatalog && (
                <div className="mt-3 flex items-center gap-2.5 rounded-lg bg-brand-50 border border-brand-100 px-3 py-2">
                  <AuthorityMark code={selectedCatalog.code} name={selectedCatalog.short} className="w-10 h-10" />
                  <div className="min-w-0">
                    <div className="text-[12px] font-bold text-slate-900 truncate">
                      {(selectedAuthority && (selectedAuthority.short_name || selectedAuthority.code)) || selectedCatalog.short}
                    </div>
                    <div className="text-[11px] text-slate-600 truncate">{selectedCatalog.type}</div>
                  </div>
                </div>
              )}
            </section>

            {/* 3. Timeline */}
            <section className="rounded-xl border border-sky-100 bg-white p-3.5 shadow-sm">
              <div className="flex items-center gap-2 mb-2.5">
                <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-sky-600 text-white text-[10px] font-bold shrink-0">3</span>
                <div>
                  <h4 className="text-[12px] font-bold text-slate-900">Status &amp; dates</h4>
                  <p className="text-[10px] text-slate-500">Where it stands and when it is due</p>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelCls}>Starting status <span className="text-rose-600">*</span></label>
                  <select
                    value={formData.current_status}
                    onChange={(e) => setFormData({ ...formData, current_status: e.target.value })}
                    className={`${fieldCls} font-semibold`}
                  >
                    {CREATE_STATUSES.map(st => <option key={st} value={st}>{st}</option>)}
                  </select>
                  <p className="text-[10px] text-slate-500 mt-1">Submission and approval need documents and manager sign-off later.</p>
                </div>
                <div>
                  <label className={labelCls}>Reference #</label>
                  <input
                    type="text"
                    placeholder="Optional"
                    value={formData.reference_number}
                    onChange={(e) => setFormData({ ...formData, reference_number: e.target.value })}
                    className={`${fieldCls} font-mono`}
                  />
                </div>
                <div>
                  <label className={labelCls}>Submission</label>
                  <input
                    type="date"
                    value={formData.submission_date}
                    onChange={(e) => setFormData({ ...formData, submission_date: e.target.value })}
                    className={fieldCls}
                  />
                </div>
                <div>
                  <label className={labelCls}>Deadline</label>
                  <input
                    type="date"
                    value={formData.official_deadline}
                    onChange={(e) => setFormData({ ...formData, official_deadline: e.target.value })}
                    className={fieldCls}
                  />
                </div>
              </div>
            </section>

            {/* Document (mandatory) */}
            <section className="rounded-xl border border-emerald-100 bg-white p-3.5 shadow-sm">
              <div className="flex items-center gap-2 mb-2.5">
                <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white text-[10px] font-bold shrink-0">*</span>
                <div>
                  <h4 className="text-[12px] font-bold text-slate-900">Supporting document</h4>
                  <p className="text-[10px] text-slate-500">Required — PDF, PNG or JPEG</p>
                </div>
              </div>
              <div className="space-y-2.5">
                <div>
                  <label className={labelCls}>Document title</label>
                  <input
                    type="text"
                    placeholder="Defaults to file name"
                    value={documentTitle}
                    onChange={(e) => setDocumentTitle(e.target.value)}
                    className={fieldCls}
                  />
                </div>
                <div>
                  <label className={labelCls}>File <span className="text-rose-600">*</span></label>
                  <input
                    type="file"
                    required
                    accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                    onChange={(e) => {
                      setDocumentFile(e.target.files?.[0] || null);
                      setFormError('');
                    }}
                    className="block w-full text-[12px] text-slate-700 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-slate-900 file:text-white file:text-[11px] file:font-semibold"
                    data-testid="create-approval-file"
                  />
                  {documentFile && (
                    <p className="text-[11px] text-slate-600 mt-1 truncate">{documentFile.name}</p>
                  )}
                </div>
                {formError && (
                  <p className="text-[11px] text-rose-700 font-semibold" role="alert">{formError}</p>
                )}
              </div>
            </section>

            {/* 4. Ownership */}
            <section className="rounded-xl border border-amber-100 bg-white p-3.5 shadow-sm">
              <div className="flex items-center gap-2 mb-2.5">
                <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-amber-500 text-white text-[10px] font-bold shrink-0">4</span>
                <div>
                  <h4 className="text-[12px] font-bold text-slate-900">Who owns it?</h4>
                  <p className="text-[10px] text-slate-500">Assignee and priority</p>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelCls}>Assigned to</label>
                  {currentUser.role === 'Legal Executive' ? (
                    <div className={`${fieldCls} bg-amber-50/50 text-slate-800 font-semibold`}>{currentUser.name} (you)</div>
                  ) : (
                    <div className="max-h-28 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 divide-y divide-slate-100">
                      {caseWorkers.map(u => (
                        <label key={u.id} className="flex items-center gap-2 px-3 py-1.5 cursor-pointer hover:bg-white">
                          <input type="checkbox" checked={formData.assigned_to_ids.includes(String(u.id))} onChange={() => toggleAssignee(u.id)} />
                          <span className="font-medium text-slate-800">{u.name}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
                <div>
                  <label className={labelCls}>Priority</label>
                  <select
                    value={formData.priority}
                    onChange={(e) => setFormData({ ...formData, priority: e.target.value })}
                    className={`${fieldCls} font-semibold`}
                  >
                    <option value="Auto">Automatic (from dates)</option>
                    <option value="Low">Low</option>
                    <option value="Medium">Medium</option>
                    <option value="High">High</option>
                    <option value="Critical">Critical</option>
                  </select>
                </div>
              </div>
            </section>

            {/* Optional extras — renewal tracking starts only when Approved */}
            <div className="rounded-xl border border-slate-200 overflow-hidden bg-white shadow-sm">
              <button
                type="button"
                onClick={() => setShowExtras(v => !v)}
                className="w-full flex items-center justify-between px-3.5 py-2.5 bg-slate-50 hover:bg-slate-100 text-left"
              >
                <span className="text-[12px] font-bold text-slate-700">Fees &amp; notes</span>
                <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{showExtras ? 'Hide' : 'Optional'}</span>
              </button>
              {showExtras && (
                <div className="p-3.5 space-y-3 border-t border-slate-100">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className={labelCls}>Govt fee (INR)</label>
                      <input
                        type="number"
                        placeholder="0"
                        value={formData.fee_amount}
                        onChange={(e) => setFormData({ ...formData, fee_amount: e.target.value })}
                        className={`${fieldCls} font-mono`}
                      />
                    </div>
                    <div>
                      <label className={labelCls}>Challan / receipt</label>
                      <input
                        type="text"
                        placeholder="Optional"
                        value={formData.challan_number}
                        onChange={(e) => setFormData({ ...formData, challan_number: e.target.value })}
                        className={`${fieldCls} font-mono`}
                      />
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                    Renewal tracking (issue date, validity, lead period) is collected when the approval is marked <strong>Approved</strong>.
                  </div>
                  <div>
                    <label className={labelCls}>Notes</label>
                    <textarea
                      rows={2}
                      placeholder="Drawings, stipulations, pending docs…"
                      value={formData.remarks}
                      onChange={(e) => setFormData({ ...formData, remarks: e.target.value })}
                      className={fieldCls}
                    ></textarea>
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 px-5 py-3 border-t border-slate-200 bg-white shrink-0">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg text-[12px] font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white rounded-lg text-[12px] font-bold shadow-sm"
            >
              {loading ? 'Creating…' : 'Create approval'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 19. MODAL: UPLOAD DOCUMENT (Meon RERA Inspired)
// ============================================================================
function UploadDocumentModal({ projects, approvals, defaultProjectId, defaultApprovalId, currentUser, onClose, onSuccess }) {
  const [projectId, setProjectId] = useState(defaultProjectId || (projects[0]?.id || ''));
  const [approvalId, setApprovalId] = useState(defaultApprovalId || '');
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('Supporting Documents');
  const [authorityName, setAuthorityName] = useState('HMDA');
  const [version, setVersion] = useState('v1.0');
  const [file, setFile] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading, loadingRef] = useLoadingFlag();

  const categories = [
    'Application Forms',
    'Building Plans',
    'NOCs',
    'Registration Certificates',
    'Approval Letters',
    'Supporting Documents',
    'Renewal Documents'
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loadingRef.current) return; // duplicate submission
    // The server checks all of this again; these checks just save a round trip.
    if (!file) {
      setError('Choose a file to upload. A document cannot be registered without its file.');
      return;
    }
    if (file.size === 0) {
      setError('The selected file is empty.');
      return;
    }
    if (file.size > 50 * 1024 * 1024) {
      setError('The file is too large. The maximum upload size is 50 MB.');
      return;
    }
    setError('');
    setLoading(true);
    try {
      const formData = new FormData();
      formData.append('project_id', projectId);
      if (approvalId) formData.append('approval_id', approvalId);
      formData.append('title', title);
      formData.append('category', category);
      formData.append('authority_name', authorityName);
      formData.append('version', version);
      formData.append('uploaded_by', currentUser.name);
      formData.append('uploaded_by_role', currentUser.role);
      formData.append('file', file);

      const res = await fetch('/api/documents', {
        method: 'POST',
        body: formData
      });
      if (res.ok) {
        onSuccess();
      } else {
        setError(await errorMessage(res, 'Failed to upload document'));
      }
    } catch (err) {
      console.error(err);
      setError('The document could not be uploaded. Check your connection and try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200" onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-5 py-4 bg-slate-800 text-white flex items-center justify-between">
          <h3 className="font-bold text-sm">Upload Statutory Document</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3.5 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">Document Title *</label>
            <input
              required
              type="text"
              placeholder="e.g. Fire Provisional NOC Sanction Order"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-bold"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Select Project *</label>
              <select
                required
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              >
                {projects.map(p => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Link to Approval Record</label>
              <select
                value={approvalId}
                onChange={(e) => setApprovalId(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2"
              >
                <option value="">-- General Project Document --</option>
                {approvals.filter(a => String(a.project_id) === String(projectId)).map(a => (
                  <option key={a.id} value={a.id}>{a.approval_code} - {a.approval_type}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <label className="block font-bold text-slate-700 mb-1">Document Category *</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
              >
                {categories.map(c => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Version</label>
              <input
                type="text"
                placeholder="v1.0"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono"
              />
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Issuing Authority</label>
            <input
              type="text"
              placeholder="e.g. Fire Services, HMDA, TSRERA, AAI, TSPCB..."
              value={authorityName}
              onChange={(e) => setAuthorityName(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            />
          </div>

          {/* File Picker */}
          <div>
            <label className="block font-bold text-slate-700 mb-1" htmlFor="upload-file">Select File *</label>
            <input
              id="upload-file"
              type="file"
              onChange={(e) => { setFile(e.target.files[0] || null); setError(''); }}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 text-xs file:mr-3 file:py-1 file:px-3 file:rounded file:border-0 file:text-xs file:font-semibold file:bg-brand-600 file:text-white hover:file:bg-brand-700"
            />
            <p className="text-[10px] text-slate-400 mt-1">
              Any file type up to 50 MB. PDF, PNG and JPG files must be genuine and can be previewed here;
              other files (DOCX, XLSX, DWG...) are stored as they are and can be downloaded.
            </p>
          </div>

          {error && (
            <div
              role="alert"
              data-testid="upload-error"
              className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 font-semibold"
            >
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded font-bold shadow"
            >
              {loading ? 'Uploading...' : 'Save & Archive'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 20. MODAL: HIGH FIDELITY DOCUMENT PREVIEW
// ============================================================================
function DocumentPreviewModal({ docId, onClose, currentUser, onVerifySuccess, showToast }) {
  const [doc, setDoc] = useState(null);
  const [contentFailed, setContentFailed] = useState(false);
  const [verifyPrompt, setVerifyPrompt] = useState(null);
  const [verifyBusy, setVerifyBusy] = useState(false);
  const verifyInFlight = useRef(false);

  // Escape closes the preview, like the close button.
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape' && !verifyPrompt) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, verifyPrompt]);

  useEffect(() => {
    let ignore = false;
    setDoc(null);            // never show the previous document while this one loads
    setContentFailed(false);
    apiGet(`/api/documents/${docId}/preview`)
      .then(d => {
        if (!ignore) setDoc(d);
      })
      .catch(err => {
        if (ignore) return;
        console.error(err);
        showToast(`Could not load document: ${err.message}`, 'error');
        onClose();
      });
    return () => { ignore = true; };
  }, [docId]);

  if (!doc) return null;

  // What the server says about this file: mode is 'pdf' or 'image' (shown inline), 'unsupported'
  // or 'invalid' (download only) or 'unavailable' (the file is missing).
  const preview = doc.preview || { mode: 'unavailable', file_available: false, reason: 'The file for this document is not available.' };
  const showsInline = (preview.mode === 'pdf' || preview.mode === 'image') && !contentFailed;
  const messageTitle = contentFailed ? 'The preview could not be loaded' :
    preview.mode === 'unavailable' ? 'This file is unavailable' :
    preview.mode === 'invalid' ? 'This file cannot be previewed' :
    'Preview is not available for this file type';
  const messageText = contentFailed
    ? 'The file could not be displayed. You can still download it.'
    : preview.reason;

  const handleVerifyConfirm = async (remarks) => {
    if (!verifyPrompt || verifyInFlight.current) return;
    verifyInFlight.current = true;
    setVerifyBusy(true);
    try {
      const res = await fetch(`/api/documents/${docId}/verify`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          verification_status: verifyPrompt,
          verification_remarks: remarks || (
            verifyPrompt === 'Verified' ? `Verified by ${currentUser.name}` : ''
          ),
        })
      });
      if (res.ok) {
        setVerifyPrompt(null);
        onVerifySuccess();
        onClose();
      } else {
        showToast(await errorMessage(res, 'Failed to update document verification'), 'error');
      }
    } catch (e) {
      console.error(e);
      showToast('Error updating document verification', 'error');
    } finally {
      verifyInFlight.current = false;
      setVerifyBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4"
      onMouseDown={backdropClose(onClose)}
    >
      <div className="bg-white rounded-xl shadow-2xl max-w-3xl w-full max-h-[90vh] flex flex-col overflow-hidden border border-slate-200 animate-in zoom-in-95 duration-150" onMouseDown={(e) => e.stopPropagation()}>
        
        {/* Header — Doc Code / uploader live here (not in the repository table) */}
        <div className="px-5 py-3.5 bg-slate-800 text-white flex items-center justify-between flex-shrink-0">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 mb-0.5">
              <span className="font-mono text-xs font-bold text-white bg-black/30 px-2 py-0.5 rounded border border-white/15" title="Document code">
                {doc.document_code}
              </span>
              <span className="text-slate-400">·</span>
              <span className="text-xs text-slate-200 font-semibold truncate">{doc.project_name}</span>
            </div>
            <h3 className="font-bold text-base text-white leading-snug">{doc.title}</h3>
          </div>
          <button onClick={onClose} className="text-slate-300 hover:text-white shrink-0">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        {/* Metadata Strip — version + uploader (removed from repository table) */}
        <div className="px-5 py-2.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs flex-shrink-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="text-slate-700">Category: <strong className="text-slate-900 font-semibold">{doc.category}</strong></span>
            <span className="text-slate-300">·</span>
            <span className="inline-flex items-center gap-1.5 text-slate-700">
              Authority:
              {doc.authority_name ? (
                <AuthorityLabel code={doc.authority_code} name={doc.authority_name} size="md" />
              ) : (
                <strong className="text-slate-900 font-semibold">General</strong>
              )}
            </span>
            <span className="text-slate-300">·</span>
            <span className="text-slate-700">Uploaded by: <strong className="text-slate-900 font-semibold">{doc.uploaded_by || '—'}</strong></span>
            <span className="text-slate-300">·</span>
            <span className="text-slate-700">Date: <strong className="font-mono text-slate-900 font-semibold">{displayDate(doc.upload_date)}</strong></span>
            <span className="text-slate-300">·</span>
            <span className="text-slate-700">Version: <strong className="font-mono text-slate-900 font-semibold">{doc.version || '—'}</strong></span>
            <span className="text-slate-300">·</span>
            <span className="text-slate-700">Size: <strong className="font-mono text-slate-900 font-semibold">{doc.file_size || '—'}</strong></span>
          </div>

          <div className="flex items-center gap-2">
            <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
              doc.verification_status === 'Verified' ? 'bg-emerald-100 text-emerald-800' :
              doc.verification_status === 'Rejected' ? 'bg-rose-100 text-rose-800' : 'bg-amber-100 text-amber-800'
            }`}>
              {doc.verification_status}
            </span>
            {preview.file_available && (
              <button
                type="button"
                onClick={() => downloadDocument(doc.id, showToast)}
                className={`${btnPrimary} ${btnCompact}`}
              >
                <Icon name="download" className="w-3.5 h-3.5" />
                <span>Download File</span>
              </button>
            )}
          </div>
        </div>

        {/* The document itself: the real PDF or image, or a clear explanation with a Download action */}
        <div className="flex-1 overflow-y-auto p-4 bg-slate-100 min-h-[300px]">
          {preview.mode === 'pdf' && showsInline && (
            <div className="space-y-2">
              <iframe
                data-testid="preview-pdf"
                title={`Preview of ${doc.title}`}
                src={preview.content_url}
                className="w-full h-[65vh] bg-white rounded-lg border border-slate-300"
              />
              <div className="text-[11px] text-slate-500 text-center">
                Cannot see the PDF?{' '}
                <a href={preview.content_url} target="_blank" rel="noopener noreferrer" className="text-slate-800 font-semibold underline">
                  Open it in a new tab
                </a>{' '}or use Download File above.
              </div>
            </div>
          )}
          {preview.mode === 'image' && showsInline && (
            <div className="bg-white rounded-lg border border-slate-300 p-3 flex justify-center">
              <img
                data-testid="preview-image"
                src={preview.content_url}
                alt={doc.title}
                onError={() => setContentFailed(true)}
                className="max-w-full max-h-[65vh] object-contain"
              />
            </div>
          )}
          {!showsInline && (
            <div data-testid="preview-message" className="bg-white rounded-lg border border-slate-300 p-8 text-center max-w-xl mx-auto space-y-3">
              <Icon
                name={preview.mode === 'unsupported' ? 'download' : 'alertTriangle'}
                className={`w-8 h-8 mx-auto ${preview.mode === 'unsupported' ? 'text-slate-400' : 'text-amber-500'}`}
              />
              <div className="font-sans font-bold text-sm text-slate-900">{messageTitle}</div>
              <p className="font-sans text-xs text-slate-600 leading-relaxed">{messageText}</p>
              {preview.file_available && (
                <button
                  type="button"
                  onClick={() => downloadDocument(doc.id, showToast)}
                  className={btnPrimary}
                >
                  <Icon name="download" className="w-3.5 h-3.5" />
                  <span>Download File</span>
                </button>
              )}
            </div>
          )}
        </div>

        {/* Footer Actions */}
        {isPrivilegedRole(currentUser) && (
          <div className="px-5 py-3 bg-white border-t border-slate-200 flex items-center justify-between text-xs flex-shrink-0 gap-3">
            <span className="text-slate-500 italic">
              {doc.verification_status === 'Pending'
                ? 'As Legal Manager, verify or reject this statutory document:'
                : `Current status: ${doc.verification_status}. You can undo if this was accidental.`}
            </span>
            <div className="flex items-center gap-2 flex-shrink-0">
              {doc.verification_status === 'Pending' && (
                <>
                  <button type="button" onClick={() => setVerifyPrompt('Rejected')} className={btnDanger}>
                    Reject
                  </button>
                  <button type="button" onClick={() => setVerifyPrompt('Verified')} className={btnSuccess}>
                    Verify &amp; Certify
                  </button>
                </>
              )}
              {(doc.verification_status === 'Verified' || doc.verification_status === 'Rejected') && (
                <button type="button" onClick={() => setVerifyPrompt('Pending')} className={btnSecondary}>
                  Undo verification
                </button>
              )}
            </div>
          </div>
        )}

      </div>

      {verifyPrompt && (
        <DocumentVerifyConfirmModal
          doc={doc}
          intent={verifyPrompt}
          busy={verifyBusy}
          onClose={() => !verifyBusy && setVerifyPrompt(null)}
          onConfirm={handleVerifyConfirm}
        />
      )}
    </div>
  );
}

// ============================================================================
// 21. MODAL: RECORD VERIFIED STATUTORY DEADLINE (Section 6 Requirement)
// ============================================================================
const REGULATORY_DATE_TYPES = [
  { value: 'official_deadline', label: 'Official statutory deadline', hint: 'The date the authority must decide by (open approvals).' },
  { value: 'validity_expiry_date', label: 'Certificate validity / expiry date', hint: 'The date the approval or certificate stops being valid.' },
  { value: 'renewal_due_date', label: 'Renewal due date', hint: 'The date a renewal application must be filed by.' }
];

function VerifiedDeadlineModal({ approvals, currentUser, onClose, onSuccess, defaultApprovalId }) {
  const [approvalId, setApprovalId] = useState(
    (approvals.find(a => a.id === defaultApprovalId) || approvals[0])?.id || ''
  );
  const [dateType, setDateType] = useState('official_deadline');
  const [actReference, setActReference] = useState('');
  const [verifiedDate, setVerifiedDate] = useState('');
  const [regulatoryNotes, setRegulatoryNotes] = useState('');
  const [sourceDocumentId, setSourceDocumentId] = useState('');
  const [sourceDocuments, setSourceDocuments] = useState([]);
  const [formError, setFormError] = useState('');
  const [loading, setLoading, loadingRef] = useLoadingFlag();

  // The citation may point at one of this approval's documents (the gazette notice, the order).
  useEffect(() => {
    let cancelled = false;
    setSourceDocumentId('');
    setSourceDocuments([]);
    if (!approvalId) return undefined;
    apiGet(`/api/approvals/${approvalId}`)
      .then(d => { if (!cancelled) setSourceDocuments(d.documents || []); })
      .catch(() => { /* the document is optional */ });
    return () => { cancelled = true; };
  }, [approvalId]);

  const statutoryActPresets = [
    'TS-bPASS Act 2020, Section 7 - Mandatory 21-Day Period for Disposal',
    'Telangana Fire Services Act 1999, Section 13(2) & Rules - 15-Day Shortfall Response Period',
    'Telangana Electricity Regulatory Commission Distribution Code 2014, Regulation 4.2 - 60-Day SLA',
    'RERA Act 2016, Section 5 - 30-Day Mandatory Statutory Registration Timeline',
    'Water (P&CP) Act 1974 & Air Act 1981, Section 25 - 120-Day Statutory CFE Scrutiny Window',
    'AAI (Height Restrictions for Safeguarding of Aircraft Operations) Rules 2015, Schedule-II'
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loadingRef.current) return; // duplicate submission
    setFormError('');
    setLoading(true);
    try {
      const res = await fetch('/api/deadlines/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          approval_id: Number(approvalId),
          date_type: dateType,
          statutory_act_reference: actReference,
          verified_deadline_date: verifiedDate,
          source_document_id: sourceDocumentId ? Number(sourceDocumentId) : null,
          entered_by: currentUser.name,
          user_role: currentUser.role,
          regulatory_notes: regulatoryNotes
        })
      });
      if (res.ok) {
        onSuccess();
      } else {
        setFormError(await errorMessage(res, 'Failed to record verified deadline'));
      }
    } catch (err) {
      console.error(err);
      setFormError('Error recording verified deadline. Check the connection and try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full overflow-hidden border border-slate-200" onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-5 py-4 bg-slate-800 text-white flex items-center justify-between">
          <div>
            <h3 className="font-bold text-sm">Record Verified Regulatory Date</h3>
            <p className="text-[11px] text-slate-300">Section 6: Cite official regulatory Act/Rule citation</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div>
            <label className="block font-bold text-slate-700 mb-1">Select Approval Record *</label>
            <select
              required
              value={approvalId}
              onChange={(e) => setApprovalId(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
            >
              {approvals.map(a => (
                <option key={a.id} value={a.id}>{a.approval_code} - {a.project_name} ({a.approval_type})</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Which date is this? *</label>
            <select
              value={dateType}
              onChange={(e) => { setDateType(e.target.value); setFormError(''); }}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-semibold"
            >
              {REGULATORY_DATE_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
            <p className="text-[10px] text-slate-400 mt-1">{REGULATORY_DATE_TYPES.find(t => t.value === dateType).hint}</p>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Statutory Act &amp; Section Citation *</label>
            <input
              required
              list="act-presets"
              type="text"
              placeholder="e.g. TS-bPASS Act 2020, Section 7 - Mandatory 21-Day Period"
              value={actReference}
              onChange={(e) => setActReference(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-bold"
            />
            <datalist id="act-presets">
              {statutoryActPresets.map(p => <option key={p} value={p} />)}
            </datalist>
            <p className="text-[10px] text-slate-400 mt-1">Select from standard presets or input official gazette / rule reference.</p>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Verified Date *</label>
            <input
              required
              type="date"
              value={verifiedDate}
              onChange={(e) => setVerifiedDate(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2 font-mono font-bold"
            />
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Source Document <span className="text-slate-400 font-normal">(optional)</span></label>
            <select
              value={sourceDocumentId}
              onChange={(e) => setSourceDocumentId(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            >
              <option value="">None cited</option>
              {sourceDocuments.map(d => (
                <option key={d.id} value={d.id}>{d.document_code} - {d.title}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">Legal Officer Verification Notes</label>
            <textarea
              rows={3}
              placeholder="Cite notice date, government circular number, or reason for calculating this deadline..."
              value={regulatoryNotes}
              onChange={(e) => setRegulatoryNotes(e.target.value)}
              className="w-full bg-slate-50 border border-slate-200 rounded p-2"
            ></textarea>
          </div>

          {formError && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-medium" role="alert">
              {formError}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded font-bold shadow"
            >
              {loading ? 'Recording...' : 'Record Verified Date'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ============================================================================
// 22. WORKFLOW: PRIORITY, EXPEDITE REQUESTS, RENEWALS, REGULATORY DATES
//     Shared by the approval drawer and the Deadlines page. The server decides what is
//     allowed (and enforces it); these components show its answers and send the changes.
// ============================================================================

// Sends JSON and returns { ok, data } or { ok: false, error } so callers can show the message inline.
async function sendJson(url, method, body) {
  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
    const data = await readJson(res);
    if (!res.ok) return { ok: false, error: (data && data.error) || `Request failed (HTTP ${res.status})` };
    return { ok: true, data: data || {} };
  } catch (err) {
    console.error(err);
    return { ok: false, error: 'Could not reach the server. Check the connection and try again.' };
  }
}

function InlineError({ children }) {
  if (!children) return null;
  return (
    <div className="p-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-medium" role="alert">
      {children}
    </div>
  );
}

// Marks a regulatory date that still matches its latest cited (verified) entry.
function VerifiedTag({ info }) {
  if (!info || !info.verified) return null;
  return (
    <span
      title={`Verified by ${info.entered_by} on ${displayDate(info.entered_date)}: ${info.statutory_act_reference}`}
      className="ml-1.5 px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-emerald-100 text-emerald-800 border border-emerald-200 align-middle"
    >
      Verified
    </span>
  );
}

const EXPEDITE_STATUS_STYLE = {
  Pending: 'bg-amber-100 text-amber-800',
  Approved: 'bg-emerald-100 text-emerald-800',
  Rejected: 'bg-rose-100 text-rose-800',
  Cancelled: 'bg-slate-100 text-slate-600'
};

const RENEWAL_STATUS_STYLE = {
  Initiated: 'bg-slate-100 text-slate-700',
  Submitted: 'bg-blue-100 text-blue-800',
  'Under Review': 'bg-purple-100 text-purple-800',
  'Clarification Required': 'bg-orange-100 text-orange-800',
  Approved: 'bg-emerald-100 text-emerald-800',
  Rejected: 'bg-rose-100 text-rose-800',
  Cancelled: 'bg-slate-100 text-slate-600'
};

function ModalShell({ title, subtitle, onClose, children, wide = false }) {
  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div
        className={`bg-white rounded-xl shadow-2xl ${wide ? 'max-w-2xl' : 'max-w-lg'} w-full max-h-[90vh] flex flex-col overflow-hidden border border-slate-200`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 bg-slate-800 text-white flex items-center justify-between flex-shrink-0">
          <div className="min-w-0">
            <h3 className="font-bold text-sm">{title}</h3>
            {subtitle && <p className="text-[11px] text-slate-300 font-mono truncate">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white" aria-label="Close">
            <Icon name="xCircle" className="w-5 h-5" />
          </button>
        </div>
        <div className="overflow-y-auto">{children}</div>
      </div>
    </div>
  );
}

/** Confirm verify / undo / reject for documents (managers). */
function DocumentVerifyConfirmModal({ doc, intent, onClose, onConfirm, busy }) {
  const [remarks, setRemarks] = useState('');
  const titles = {
    Verified: 'Verify this document?',
    Rejected: 'Reject this document?',
    Pending: 'Undo verification?',
  };
  const blurb = {
    Verified: 'Confirm you have reviewed the file and want to mark it Verified.',
    Rejected: 'The document will be marked Rejected. Remarks are required.',
    Pending: 'Verification will be cleared back to Pending. This is logged in audit history.',
  };
  const needsRemarks = intent === 'Rejected' || intent === 'Pending';
  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4" onMouseDown={backdropClose(onClose)}>
      <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 overflow-hidden" onMouseDown={(e) => e.stopPropagation()} data-testid="doc-verify-confirm">
        <div className="px-5 py-4 bg-slate-800 text-white">
          <h3 className="font-bold text-sm">{titles[intent] || 'Confirm'}</h3>
          <p className="text-[11px] text-slate-300 font-mono mt-0.5 truncate">{doc.document_code} — {doc.title}</p>
        </div>
        <div className="p-5 space-y-3 text-xs">
          <p className="text-slate-600">{blurb[intent]}</p>
          <div>
            <label className="block font-semibold text-slate-700 mb-1">
              Remarks{needsRemarks ? ' *' : ' (optional)'}
            </label>
            <textarea
              rows={3}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              className="w-full border border-slate-200 rounded-lg p-2 text-slate-800"
              placeholder={needsRemarks ? 'Required' : 'Optional note'}
            />
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={onClose} className={btnGhost} disabled={busy}>Cancel</button>
            <button
              type="button"
              disabled={busy || (needsRemarks && !remarks.trim())}
              onClick={() => onConfirm(remarks.trim())}
              className={intent === 'Rejected' ? btnDanger : intent === 'Pending' ? btnSecondary : btnSuccess}
            >
              {busy ? 'Saving…' : (intent === 'Pending' ? 'Undo verification' : intent === 'Rejected' ? 'Reject' : 'Verify')}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---- Priority --------------------------------------------------------------
function PriorityPanel({ data, currentUser, onChanged, showToast, compact = false }) {
  const manual = !!data.priority_manual;
  const chosen = manual ? (data.base_priority || data.priority) : 'Auto';
  const [priority, setPriority] = useState(chosen);
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const closed = isClosedStatus(data.current_status);
  const canEdit = canModifyApproval(currentUser, data) && !closed;

  useEffect(() => { setPriority(chosen); setReason(''); setError(''); }, [data.id, data.priority, data.base_priority, data.priority_manual]);

  const save = async () => {
    if (busy) return;
    setBusy(true);
    setError('');
    const result = await sendJson(`/api/approvals/${data.id}/priority`, 'PATCH', { priority, reason });
    setBusy(false);
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Priority updated.');
    setReason('');
    onChanged();
  };

  // In the approval drawer, the badge already appears in the toolbar — only keep controls / notes.
  const showChrome = !compact;
  const note = data.expedited ? (
    <p className="text-[11px] text-rose-800">
      Expedited{data.expedited_at ? ` on ${displayDate(data.expedited_at)}` : ''}; stays Critical until closed.
    </p>
  ) : data.expedited_at && isClosedStatus(data.current_status) ? (
    <p className="text-[11px] text-slate-600" data-testid="expedite-ended-priority-note">
      Expedited on {displayDate(data.expedited_at)}; ended when {String(data.current_status).toLowerCase()}.
    </p>
  ) : manual ? (
    <p className="text-[11px] text-slate-600" data-testid="priority-mode-note">
      Set manually to <strong>{data.priority}</strong>.
      {data.priority_suggested && data.priority_suggested !== data.priority && (
        <> The dates alone would make it <strong>{data.priority_suggested}</strong>
          {data.priority_suggested_reason ? ` (${data.priority_suggested_reason})` : ''}.</>
      )}
      {canEdit ? ' Choose "Automatic" to follow the dates again.' : ''}
    </p>
  ) : (
    <p className="text-[11px] text-slate-600" data-testid="priority-mode-note">
      Set automatically from the dates: {data.priority_reason || 'no deadline within the next 30 days'}.
      {!compact && ' Within 30 days → Medium, 15 → High, 7 or passed → Critical.'}
    </p>
  );

  if (compact && !canEdit && !data.expedited && !manual && !data.priority_reason && !(data.expedited_at && closed)) {
    return null;
  }

  return (
    <div className={`bg-white rounded-xl border border-slate-200 ${compact ? 'p-3' : 'p-4'} space-y-2`}>
      {showChrome && (
        <div className="flex items-center justify-between">
          <div className="text-xs font-bold text-slate-900 uppercase tracking-wider">Priority</div>
          <PriorityBadge priority={data.priority} auto={!!data.priority_reason} reason={data.priority_reason} expedited={!!data.expedited} manual={!!data.priority_manual} />
        </div>
      )}
      {compact && (
        <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Priority controls</div>
      )}
      {note}
      {canEdit && !data.expedited && (
        <div className={`flex flex-wrap gap-2 ${showChrome ? 'pt-1 border-t border-slate-100' : ''}`}>
          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            aria-label="Priority"
            className="bg-slate-50 border border-slate-200 rounded p-1.5 text-xs font-semibold text-slate-700"
          >
            <option value="Auto">Automatic (from dates)</option>
            {['Low', 'Medium', 'High', 'Critical'].map(p => <option key={p} value={p}>{p}</option>)}
          </select>
          <input
            type="text"
            placeholder="Reason for the change (required)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={1000}
            className="flex-1 min-w-[10rem] bg-slate-50 border border-slate-200 rounded px-2.5 py-1 text-xs"
          />
          <button
            onClick={save}
            disabled={busy || priority === chosen || reason.trim().length < 3}
            className="px-3 py-1 bg-brand-600 hover:bg-brand-700 text-white rounded text-xs font-semibold disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {busy ? 'Saving...' : 'Set priority'}
          </button>
        </div>
      )}
      <InlineError>{error}</InlineError>
    </div>
  );
}

// ---- Expedite requests -----------------------------------------------------
function ExpediteRequestForm({ approvalId, isManager, onDone, onCancel, showToast }) {
  const [reason, setReason] = useState('');
  const [requestedDate, setRequestedDate] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    const result = await sendJson(`/api/approvals/${approvalId}/expedite`, 'POST', {
      reason, requested_date: requestedDate || null
    });
    setBusy(false);
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Expedite request recorded.');
    onDone();
  };

  return (
    <form onSubmit={submit} className="space-y-3 text-xs">
      <div>
        <label className="block font-bold text-slate-700 mb-1">Why must this case be expedited? *</label>
        <textarea
          required
          rows={3}
          maxLength={1000}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="e.g. Authority hearing is next week and the project handover depends on this clearance."
          className="w-full bg-slate-50 border border-slate-200 rounded-lg p-2"
        ></textarea>
      </div>
      <div>
        <label className="block font-bold text-slate-700 mb-1">Needed by <span className="text-slate-400 font-normal">(optional)</span></label>
        <input
          type="date"
          value={requestedDate}
          min={appToday}
          onChange={(e) => setRequestedDate(e.target.value)}
          className="bg-slate-50 border border-slate-200 rounded-lg p-2"
        />
      </div>
      <p className="text-[11px] text-slate-500">
        {isManager
          ? 'The case becomes Critical priority straight away and stays Critical until it is closed.'
          : 'The request goes to the Legal Manager. The case becomes Critical only when they approve it.'}
      </p>
      <InlineError>{error}</InlineError>
      <div className="flex items-center justify-end gap-2">
        {onCancel && (
          <button type="button" onClick={onCancel} className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium">
            Cancel
          </button>
        )}
        <button
          type="submit"
          disabled={busy}
          className="px-4 py-1.5 bg-rose-600 hover:bg-rose-700 text-white rounded-lg font-bold shadow disabled:opacity-50"
        >
          {busy ? 'Sending...' : (isManager ? 'Expedite Case' : 'Request Expedite')}
        </button>
      </div>
    </form>
  );
}

function ExpediteModal({ approval, currentUser, onClose, onSuccess, showToast }) {
  return (
    <ModalShell title="Expedite Case" subtitle={`${approval.approval_code} - ${approval.approval_type}`} onClose={onClose}>
      <div className="p-5">
        <ExpediteRequestForm
          approvalId={approval.id}
          isManager={isPrivilegedRole(currentUser)}
          showToast={showToast}
          onCancel={onClose}
          onDone={onSuccess}
        />
      </div>
    </ModalShell>
  );
}

// One request in a list, with the decision buttons that apply to the current user.
function ExpediteRequestRow({ req, currentUser, showToast, onChanged, showApproval = false, onOpenApproval }) {
  const [mode, setMode] = useState(null);          // null | 'reject'
  const [remarks, setRemarks] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const manager = isPrivilegedRole(currentUser);
  const pending = req.status === 'Pending';
  const mine = req.requested_by_id === currentUser.id;

  const act = async (action) => {
    if (busy) return;
    setBusy(true);
    setError('');
    const result = await sendJson(`/api/expedite-requests/${req.id}`, 'PATCH', { action, remarks });
    setBusy(false);
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Updated.');
    setMode(null);
    setRemarks('');
    onChanged();
  };

  return (
    <div className="text-xs p-2.5 rounded-lg border border-slate-200 space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          {showApproval && (
            <button onClick={() => onOpenApproval && onOpenApproval(req.approval_id)} className="font-mono font-bold text-brand-700 hover:underline mr-2">
              {req.approval_code}
            </button>
          )}
          <span className="font-semibold text-slate-800">{req.requested_by_name}</span>
          <span className="text-slate-400"> ({req.requested_by_role})</span>
        </div>
        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${EXPEDITE_STATUS_STYLE[req.status] || ''}`}>{req.status}</span>
      </div>
      {showApproval && <div className="text-[11px] text-slate-500">{req.project_name} - {req.approval_type}</div>}
      <div className="text-slate-700">{req.reason}</div>
      <div className="text-[11px] text-slate-400 font-mono">
        Requested {formatStamp(req.requested_at) || displayDate(req.requested_at)}{req.requested_date ? ` | needed by ${displayDate(req.requested_date)}` : ''}
      </div>
      {req.decided_by_name && (
        <div className="text-[11px] text-slate-600">
          {req.status} by <strong>{req.decided_by_name}</strong>{req.decision_remarks ? `: ${req.decision_remarks}` : ''}
        </div>
      )}
      {req.ended_at && (
        <div className="text-[11px] text-slate-500" data-testid="expedite-ended-note">
          Expedite ended {displayDate(req.ended_at)}{req.ended_reason ? `: ${req.ended_reason}` : ''}
        </div>
      )}
      {pending && (manager || mine) && (
        <div className="pt-1.5 border-t border-slate-100 space-y-1.5">
          {mode === 'reject' && (
            <input
              type="text"
              autoFocus
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder="Reason for rejecting (required)"
              className="w-full bg-slate-50 border border-slate-200 rounded px-2.5 py-1"
            />
          )}
          <div className="flex flex-wrap gap-1.5 justify-end">
            {manager && mode !== 'reject' && (
              <button onClick={() => act('approve')} disabled={busy} className="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded font-semibold disabled:opacity-50">
                Approve
              </button>
            )}
            {manager && mode !== 'reject' && (
              <button onClick={() => setMode('reject')} disabled={busy} className="px-2.5 py-1 bg-white border border-rose-300 text-rose-700 hover:bg-rose-50 rounded font-semibold">
                Reject
              </button>
            )}
            {manager && mode === 'reject' && (
              <button onClick={() => act('reject')} disabled={busy || remarks.trim().length < 3} className="px-2.5 py-1 bg-rose-600 hover:bg-rose-700 text-white rounded font-semibold disabled:opacity-50">
                Confirm Rejection
              </button>
            )}
            {mode === 'reject' && (
              <button onClick={() => { setMode(null); setError(''); }} className="px-2.5 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium">Back</button>
            )}
            {mode !== 'reject' && (
              <button onClick={() => act('cancel')} disabled={busy} className="px-2.5 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded font-medium">
                Cancel Request
              </button>
            )}
          </div>
        </div>
      )}
      <InlineError>{error}</InlineError>
    </div>
  );
}

function ExpeditePanel({ data, currentUser, syncVersion, onChanged, showToast }) {
  const [info, setInfo] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [formOpen, setFormOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiGet(`/api/approvals/${data.id}/expedite`)
      .then(d => { if (!cancelled) { setInfo(d); setLoadError(''); } })
      .catch(err => { if (!cancelled) setLoadError(err.message); });
    return () => { cancelled = true; };
  }, [data.id, syncVersion]);

  if (loadError) return null;
  if (!info) return null;
  const requests = info.requests || [];
  const canRequest = info.can_request && canModifyApproval(currentUser, data);
  if (requests.length === 0 && !canRequest) return null;   // nothing to show to a read-only user

  const reload = () => { setFormOpen(false); onChanged(); };

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2.5">
      <div className="flex items-center justify-between">
        <div className="text-xs font-bold text-slate-900 uppercase tracking-wider">Expedite Requests</div>
        {info.expedited && <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-600 text-white uppercase">Expedited</span>}
        {!info.expedited && canRequest && !formOpen && (
          <button onClick={() => setFormOpen(true)} className="px-2.5 py-1 bg-rose-600 hover:bg-rose-700 text-white rounded text-xs font-semibold">
            {info.can_decide ? 'Expedite Case' : 'Request Expedite'}
          </button>
        )}
      </div>
      {formOpen && (
        <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
          <ExpediteRequestForm
            approvalId={data.id}
            isManager={info.can_decide}
            showToast={showToast}
            onCancel={() => setFormOpen(false)}
            onDone={reload}
          />
        </div>
      )}
      {!formOpen && !info.can_request && info.cannot_request_reason && !info.expedited && requests.length > 0 && (
        <p className="text-[11px] text-slate-500">{info.cannot_request_reason}</p>
      )}
      <div className="space-y-2">
        {requests.map(r => (
          <ExpediteRequestRow key={r.id} req={r} currentUser={currentUser} showToast={showToast} onChanged={onChanged} />
        ))}
      </div>
    </div>
  );
}

// Managers' queue on the Deadlines page: requests waiting for a decision.
function PendingExpediteQueue({ currentUser, syncVersion, onChanged, onOpenApproval, showToast }) {
  const [items, setItems] = useState([]);
  const manager = isPrivilegedRole(currentUser);

  useEffect(() => {
    if (!manager) return undefined;
    let cancelled = false;
    apiGet('/api/expedite-requests?status=Pending')
      .then(d => { if (!cancelled) setItems(d); })
      .catch(err => console.error('Could not load expedite requests', err));
    return () => { cancelled = true; };
  }, [manager, syncVersion]);

  if (!manager || items.length === 0) return null;
  return (
    <div className="bg-white rounded-xl border border-amber-300 shadow-sm overflow-hidden">
      <div className="p-4 bg-amber-50 border-b border-amber-200">
        <h3 className="font-bold text-amber-900 text-sm">Expedite requests awaiting decision ({items.length})</h3>
        <p className="text-[11px] text-amber-700 mt-0.5">Approving makes the case Critical priority until it is closed.</p>
      </div>
      <div className="p-4 space-y-2.5">
        {items.map(r => (
          <ExpediteRequestRow
            key={r.id}
            req={r}
            currentUser={currentUser}
            showToast={showToast}
            onChanged={onChanged}
            showApproval
            onOpenApproval={onOpenApproval}
          />
        ))}
      </div>
    </div>
  );
}

// ---- Renewals --------------------------------------------------------------
const RENEWAL_NEEDS_REMARKS = ['Clarification Required', 'Rejected', 'Cancelled'];

function RenewalManager({ approval, syncVersion, onChanged, showToast }) {
  const [info, setInfo] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [startDate, setStartDate] = useState(appToday);
  const [startRemarks, setStartRemarks] = useState('');
  const [details, setDetails] = useState({ authority_reference_number: '', submission_date: '', fee_amount: '', challan_number: '' });
  const [lead, setLead] = useState({
    authority_lead_period: String(DEFAULT_LEAD_PERIOD),
    authority_lead_unit: DEFAULT_LEAD_UNIT,
    renewal_due_date: '',
  });
  const [dueManual, setDueManual] = useState(false);
  const [target, setTarget] = useState(null);                 // the stage the user is moving to
  const [stage, setStage] = useState({ remarks: '', new_validity_expiry_date: '', new_renewal_due_date: '' });
  const [stageDueManual, setStageDueManual] = useState(false);
  const [docTitle, setDocTitle] = useState('');
  const [docFile, setDocFile] = useState(null);
  const [fileKey, setFileKey] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = () => apiGet(`/api/approvals/${approval.id}/renewals`)
    .then(d => {
      setInfo(d);
      setLoadError('');
      const active = d.active;
      setDetails({
        authority_reference_number: (active && active.authority_reference_number) || '',
        submission_date: (active && active.submission_date) || '',
        fee_amount: active && active.fee_amount ? String(active.fee_amount) : '',
        challan_number: (active && active.challan_number) || ''
      });
      const ap = d.approval || {};
      setLead({
        authority_lead_period: ap.authority_lead_period != null ? String(ap.authority_lead_period) : String(DEFAULT_LEAD_PERIOD),
        authority_lead_unit: ap.authority_lead_unit || DEFAULT_LEAD_UNIT,
        renewal_due_date: ap.renewal_due_date || '',
      });
      setDueManual(Boolean(ap.renewal_due_date));
    })
    .catch(err => setLoadError(err.message));

  useEffect(() => { setTarget(null); setError(''); load(); }, [approval.id, syncVersion]);

  if (loadError) return <div className="p-4"><InlineError>{loadError}</InlineError></div>;
  if (!info) return <div className="p-4 text-xs text-slate-500">Loading renewal details...</div>;

  const active = info.active;
  const canAct = info.can_modify;
  const past = (info.renewals || []).filter(r => !active || r.id !== active.id);
  const appr = info.approval || {};
  const recommendedDue = recommendedRenewalDue(
    appr.validity_expiry_date, lead.authority_lead_period, lead.authority_lead_unit);
  const changed = () => { load(); onChanged(); };

  const applyLead = (patch) => {
    setLead(f => {
      const next = { ...f, ...patch };
      if (!dueManual && appr.validity_expiry_date) {
        next.renewal_due_date = recommendedRenewalDue(
          appr.validity_expiry_date, next.authority_lead_period, next.authority_lead_unit);
      }
      return next;
    });
  };

  const saveLead = () => run(async () => {
    const body = {
      authority_lead_period: lead.authority_lead_period === '' ? DEFAULT_LEAD_PERIOD : Number(lead.authority_lead_period),
      authority_lead_unit: lead.authority_lead_unit || DEFAULT_LEAD_UNIT,
      renewal_due_date: lead.renewal_due_date || null,
      renewal_required: 1,
    };
    const result = await sendJson(`/api/approvals/${approval.id}`, 'PUT', body);
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Lead period saved.');
    changed();
  });

  const run = async (fn) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try { await fn(); } finally { setBusy(false); }
  };

  const startRenewal = () => run(async () => {
    const result = await sendJson(`/api/approvals/${approval.id}/renewals`, 'POST', {
      renewal_application_date: startDate || null, remarks: startRemarks
    });
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Renewal started.');
    setStartRemarks('');
    changed();
  });

  const detailBody = () => {
    const body = {};
    if (details.authority_reference_number.trim()) body.authority_reference_number = details.authority_reference_number.trim();
    if (details.submission_date) body.submission_date = details.submission_date;
    if (details.fee_amount !== '') body.fee_amount = details.fee_amount;
    if (details.challan_number.trim()) body.challan_number = details.challan_number.trim();
    return body;
  };

  const saveDetails = () => run(async () => {
    const result = await sendJson(`/api/renewals/${active.id}/status`, 'PATCH', detailBody());
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Renewal details saved.');
    changed();
  });

  const confirmStage = () => run(async () => {
    const body = { ...detailBody(), new_status: target, remarks: stage.remarks };
    if (target === 'Approved') {
      body.new_validity_expiry_date = stage.new_validity_expiry_date;
      if (stage.new_renewal_due_date) body.new_renewal_due_date = stage.new_renewal_due_date;
    }
    const result = await sendJson(`/api/renewals/${active.id}/status`, 'PATCH', body);
    if (!result.ok) { setError(result.error); return; }
    showToast(result.data.message || 'Renewal updated.');
    setTarget(null);
    setStageDueManual(false);
    setStage({ remarks: '', new_validity_expiry_date: '', new_renewal_due_date: '' });
    changed();
  });

  const pickStageTarget = (s) => {
    const next = s === target ? null : s;
    setTarget(next);
    setError('');
    setStageDueManual(false);
    if (next === 'Approved') {
      setStage(st => ({
        ...st,
        new_renewal_due_date: st.new_validity_expiry_date
          ? recommendedRenewalDue(st.new_validity_expiry_date, lead.authority_lead_period, lead.authority_lead_unit)
          : '',
      }));
    }
  };

  const attachDocument = () => run(async () => {
    if (!docFile) { setError('Choose the renewal document to attach.'); return; }
    const form = new FormData();
    form.append('project_id', approval.project_id);
    form.append('approval_id', approval.id);
    form.append('renewal_id', active.id);
    form.append('title', docTitle.trim() || docFile.name);
    form.append('authority_name', approval.authority_short_name || '');
    form.append('file', docFile);
    try {
      const res = await fetch('/api/documents', { method: 'POST', body: form });
      if (!res.ok) { setError(await errorMessage(res, 'Failed to attach the document')); return; }
      showToast('Renewal document attached.');
      setDocTitle('');
      setDocFile(null);
      setFileKey(k => k + 1);
      changed();
    } catch (err) {
      console.error(err);
      setError('Could not upload the document. Check the connection and try again.');
    }
  });

  const inputCls = 'w-full bg-slate-50 border border-slate-200 rounded-lg p-2';

  return (
    <div className="p-4 space-y-4 text-xs">
      <div className="grid grid-cols-2 gap-3 p-3 rounded-lg bg-slate-50 border border-slate-200">
        <div>
          <div className="text-[10px] font-bold uppercase text-slate-400">Current Validity Expiry</div>
          <div className="font-mono font-bold text-slate-800 mt-0.5">{displayDate(appr.validity_expiry_date, 'Not set')}</div>
        </div>
        <div>
          <div className="text-[10px] font-bold uppercase text-slate-400">Renewal Due</div>
          <div className="font-mono font-bold text-slate-800 mt-0.5">{displayDate(appr.renewal_due_date, 'Not set')}</div>
        </div>
        <div>
          <div className="text-[10px] font-bold uppercase text-slate-400">Authority Lead Period</div>
          <div className="font-mono font-bold text-slate-800 mt-0.5">
            {leadPeriodLabel(appr.authority_lead_period, appr.authority_lead_unit)}
          </div>
        </div>
        <div>
          <div className="text-[10px] font-bold uppercase text-slate-400">Recommended Due</div>
          <div className="font-mono font-bold text-slate-800 mt-0.5">
            {displayDate(appr.recommended_renewal_due_date || recommendedDue, 'Not set')}
          </div>
        </div>
      </div>

      {(appr.preparation_should_begin || (appr.renewal_due_date && appr.renewal_due_date <= appToday)) && !active && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] text-amber-950">
          <span className="font-bold">Advance warning:</span> renewal preparation should begin
          {appr.renewal_due_date ? ` (due ${displayDate(appr.renewal_due_date)})` : ''}.
          Start the renewal application before the certificate expires on {displayDate(appr.validity_expiry_date, 'the expiry date')}.
        </div>
      )}

      {canAct && (
        <div className="p-3 rounded-lg border border-slate-200 space-y-2">
          <div className="font-bold text-slate-800">Authority lead period</div>
          <p className="text-[11px] text-slate-500">
            How far before validity expiry renewal work should start. Used to recommend the renewal due date (still editable).
          </p>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Lead period</label>
              <input type="number" min="1" disabled={!canAct} value={lead.authority_lead_period}
                onChange={(e) => applyLead({ authority_lead_period: e.target.value })} className={inputCls} />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Unit</label>
              <select disabled={!canAct} value={lead.authority_lead_unit}
                onChange={(e) => applyLead({ authority_lead_unit: e.target.value })} className={inputCls}>
                <option value="days">Days</option>
                <option value="months">Months</option>
              </select>
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Renewal due</label>
              <input type="date" disabled={!canAct} value={lead.renewal_due_date}
                onChange={(e) => { setDueManual(true); setLead({ ...lead, renewal_due_date: e.target.value }); }}
                className={inputCls} />
            </div>
          </div>
          {appr.validity_expiry_date && (
            <div className="text-[10px] text-slate-500">
              Recommended from validity − lead: {displayDate(recommendedDue, '—')}
            </div>
          )}
          <div className="flex justify-end">
            <button onClick={saveLead} disabled={busy} className="px-3 py-1 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded font-medium disabled:opacity-50">
              Save lead period
            </button>
          </div>
        </div>
      )}

      {!active && info.can_start && canAct && (
        <div className="p-3 rounded-lg border border-purple-200 bg-purple-50/40 space-y-2">
          <div className="font-bold text-purple-900">Start a renewal</div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Application date</label>
              <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className={inputCls} />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Notes</label>
              <input type="text" value={startRemarks} onChange={(e) => setStartRemarks(e.target.value)} className={inputCls} placeholder="Optional" />
            </div>
          </div>
          <div className="flex justify-end">
            <button onClick={startRenewal} disabled={busy} className="px-4 py-1.5 bg-purple-700 hover:bg-purple-800 text-white rounded-lg font-bold shadow disabled:opacity-50">
              {busy ? 'Starting...' : 'Start Renewal'}
            </button>
          </div>
        </div>
      )}
      {!active && !info.can_start && info.cannot_start_reason && (
        <p className="text-slate-600">{info.cannot_start_reason}</p>
      )}

      {active && (
        <div className="p-3 rounded-lg border border-purple-300 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <span className="font-mono font-bold text-slate-900">{active.renewal_code}</span>
              <span className="text-slate-400"> - cycle {active.cycle_number}</span>
            </div>
            <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${RENEWAL_STATUS_STYLE[active.status] || ''}`}>{active.status}</span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">Authority reference no.</label>
              <input type="text" disabled={!canAct} value={details.authority_reference_number}
                onChange={(e) => setDetails({ ...details, authority_reference_number: e.target.value })} className={`${inputCls} font-mono`} />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Submission date</label>
              <input type="date" disabled={!canAct} value={details.submission_date}
                onChange={(e) => setDetails({ ...details, submission_date: e.target.value })} className={inputCls} />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Fee (Rs.)</label>
              <input type="number" min="0" step="0.01" disabled={!canAct} value={details.fee_amount}
                onChange={(e) => setDetails({ ...details, fee_amount: e.target.value })} className={inputCls} />
            </div>
            <div>
              <label className="block font-bold text-slate-700 mb-1">Challan no.</label>
              <input type="text" disabled={!canAct} value={details.challan_number}
                onChange={(e) => setDetails({ ...details, challan_number: e.target.value })} className={`${inputCls} font-mono`} />
            </div>
          </div>
          {canAct && (
            <div className="flex justify-end">
              <button onClick={saveDetails} disabled={busy} className="px-3 py-1 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded font-medium disabled:opacity-50">
                Save Details
              </button>
            </div>
          )}

          <div className="pt-2 border-t border-slate-100 space-y-2">
            <div className="font-bold text-slate-700">Renewal documents ({active.documents.length})</div>
            {active.documents.length === 0 && <div className="text-slate-400 italic">No renewal documents yet. At least one is needed before the renewal is submitted.</div>}
            {active.documents.map(d => (
              <div key={d.id} className="flex items-center justify-between p-2 rounded border border-slate-200">
                <div className="min-w-0">
                  <div className="font-semibold text-slate-800 truncate">{d.title}</div>
                  <div className="text-[11px] text-slate-400 font-mono">{d.document_code} - {d.file_size}</div>
                </div>
                <a
                  href={`/api/documents/${d.id}/download`}
                  onClick={(e) => { e.preventDefault(); downloadDocument(d.id, showToast); }}
                  className="p-1 rounded hover:bg-slate-200 text-brand-600"
                  title="Download"
                >
                  <Icon name="download" className="w-3.5 h-3.5" />
                </a>
              </div>
            ))}
            {canAct && (
              <div className="flex flex-wrap gap-2 items-center">
                <input key={fileKey} type="file" onChange={(e) => setDocFile(e.target.files[0] || null)} className="text-[11px]" />
                <input type="text" value={docTitle} onChange={(e) => setDocTitle(e.target.value)} placeholder="Title (optional)"
                  className="flex-1 min-w-[8rem] bg-slate-50 border border-slate-200 rounded px-2.5 py-1" />
                <button onClick={attachDocument} disabled={busy || !docFile} className="px-3 py-1 bg-brand-600 hover:bg-brand-700 text-white rounded font-semibold disabled:opacity-50">
                  Attach
                </button>
              </div>
            )}
          </div>

          {canAct && (active.allowed_next_statuses || []).length > 0 && (
            <div className="pt-2 border-t border-slate-100 space-y-2">
              <div className="font-bold text-slate-700">Move the renewal to</div>
              <div className="flex flex-wrap gap-1.5">
                {active.allowed_next_statuses.map(s => (
                  <button
                    key={s}
                    onClick={() => pickStageTarget(s)}
                    className={`px-2.5 py-1 rounded font-semibold border ${target === s ? 'bg-brand-600 text-white border-brand-800' : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'}`}
                  >
                    {s}
                  </button>
                ))}
              </div>
              {target && (
                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-2">
                  {target === 'Submitted' && (
                    <p className="text-slate-600">Needs the authority reference number above and at least one renewal document.</p>
                  )}
                  {target === 'Approved' && (
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block font-bold text-slate-700 mb-1">New validity expiry date *</label>
                        <input type="date" value={stage.new_validity_expiry_date}
                          onChange={(e) => {
                            const expiry = e.target.value;
                            setStage(st => ({
                              ...st,
                              new_validity_expiry_date: expiry,
                              new_renewal_due_date: stageDueManual ? st.new_renewal_due_date
                                : recommendedRenewalDue(expiry, lead.authority_lead_period, lead.authority_lead_unit),
                            }));
                          }} className={inputCls} />
                      </div>
                      <div>
                        <label className="block font-bold text-slate-700 mb-1">
                          Next renewal due{' '}
                          <span className="text-slate-400 font-normal">
                            (default: {leadPeriodLabel(lead.authority_lead_period, lead.authority_lead_unit)} before)
                          </span>
                        </label>
                        <input type="date" value={stage.new_renewal_due_date}
                          onChange={(e) => {
                            setStageDueManual(true);
                            setStage({ ...stage, new_renewal_due_date: e.target.value });
                          }} className={inputCls} />
                      </div>
                    </div>
                  )}
                  <div>
                    <label className="block font-bold text-slate-700 mb-1">
                      Remarks{RENEWAL_NEEDS_REMARKS.includes(target) ? ' *' : ' (optional)'}
                    </label>
                    <input type="text" value={stage.remarks} onChange={(e) => setStage({ ...stage, remarks: e.target.value })} className={inputCls} />
                  </div>
                  <div className="flex justify-end gap-2">
                    <button onClick={() => setTarget(null)} className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium">Back</button>
                    <button onClick={confirmStage} disabled={busy} className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded-lg font-bold shadow disabled:opacity-50">
                      {busy ? 'Saving...' : `Move to ${target}`}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <InlineError>{error}</InlineError>

      {past.length > 0 && (
        <div className="space-y-2">
          <div className="font-bold text-slate-700">Renewal history</div>
          {past.map(r => (
            <div key={r.id} className="p-2.5 rounded-lg border border-slate-200 space-y-0.5">
              <div className="flex items-center justify-between">
                <span className="font-mono font-bold text-slate-900">{r.renewal_code} <span className="text-slate-400 font-sans font-normal">cycle {r.cycle_number}</span></span>
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${RENEWAL_STATUS_STYLE[r.status] || ''}`}>{r.status}</span>
              </div>
              {r.status === 'Approved' && (
                <div className="text-[11px] text-slate-600 font-mono">
                  Validity {displayDate(r.previous_validity_expiry_date, 'not set')} &rarr; {displayDate(r.new_validity_expiry_date)}
                  {r.new_renewal_due_date ? ` | next renewal due ${displayDate(r.new_renewal_due_date)}` : ''}
                </div>
              )}
              <div className="text-[11px] text-slate-400 font-mono">
                {r.authority_reference_number ? `Ref ${r.authority_reference_number} | ` : ''}decided {displayDate(r.decision_date || r.completed_at, '-')} | {r.documents.length} document(s)
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function RenewalModal({ approval, currentUser, onClose, onChanged, showToast, syncVersion }) {
  return (
    <ModalShell title="Certificate Renewal" subtitle={`${approval.approval_code} - ${approval.approval_type}`} onClose={onClose} wide>
      <RenewalManager approval={approval} syncVersion={syncVersion} onChanged={onChanged} showToast={showToast} />
    </ModalShell>
  );
}

function RenewalPanel({ data, currentUser, syncVersion, onChanged, showToast }) {
  const applicable = ['Approved', 'Expired'].includes(data.current_status) || (data.renewals || []).length > 0;
  if (!applicable) return null;
  const dueDays = daysFromToday(data.renewal_due_date);
  const actionNeeded = data.preparation_should_begin || (dueDays != null && dueDays <= 15);
  return (
    <div className={`rounded-2xl border shadow-sm overflow-hidden ${
      actionNeeded ? 'bg-orange-50/40 border-orange-200' : 'bg-white border-slate-200'
    }`}>
      <div className="px-4 pt-4 pb-1 flex items-center justify-between gap-2">
        <div className="text-[11px] font-bold text-slate-900 uppercase tracking-wider">Renewal management</div>
        {actionNeeded && (
          <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wide bg-orange-500 text-white">
            Action required
          </span>
        )}
      </div>
      {data.renewal_required === 1 && data.renewal_due_date && (
        <div className="px-4 pb-2">
          <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">Renewal deadline</div>
          <div className={`text-xl font-bold mt-0.5 ${
            dueDays != null && dueDays < 0 ? 'text-rose-700'
              : dueDays != null && dueDays <= 7 ? 'text-orange-600'
                : 'text-slate-900'
          }`}>
            {displayDate(data.renewal_due_date)}
          </div>
          <div className="text-[12px] font-semibold text-slate-600 mt-0.5">
            {daysRemainingLabel(data.renewal_due_date)}
          </div>
        </div>
      )}
      <RenewalManager approval={data} syncVersion={syncVersion} onChanged={onChanged} showToast={showToast} />
    </div>
  );
}

// ---- Regulatory dates and review history ----------------------------------
function ReviewHistory({ reviews }) {
  if (!reviews || reviews.length === 0) return null;
  return (
    <div className="pt-2 border-t border-slate-100 space-y-1.5">
      <div className="text-[11px] font-bold text-slate-600">Sign-off history</div>
      {reviews.map(r => (
        <div key={r.id} className="text-[11px] text-slate-600 flex items-start justify-between gap-2">
          <div className="min-w-0">
            <span className={`px-1.5 py-0.5 rounded font-bold mr-1.5 ${
              r.review_status === 'Review Approved' ? 'bg-emerald-100 text-emerald-800' :
              r.review_status === 'Changes Requested' ? 'bg-orange-100 text-orange-800' : 'bg-slate-100 text-slate-700'
            }`}>{r.review_status}</span>
            <strong>{r.reviewer_name}</strong>{r.comments ? `: ${r.comments}` : ''}
          </div>
          <span className="text-slate-400 font-mono flex-shrink-0">{formatStamp(r.created_at)}</span>
        </div>
      ))}
    </div>
  );
}

// ============================================================================
// 15. NOTIFICATIONS, USER & ROLE MANAGEMENT, AUDIT HISTORY, DASHBOARD INSIGHTS
// ============================================================================
const canViewAudit = (user) => isPrivilegedRole(user);
const canManageUsers = (user) => isPrivilegedRole(user);
const isManagerUser = (user) => user && user.role === 'Legal Manager';
const USER_ROLE_OPTIONS = ['Legal Manager', 'Legal Executive'];
const CASE_WORKER_ROLES = ['Legal Manager', 'Legal Executive'];

// JSON request that rejects with the server's message (and body, for field errors) on failure.
async function apiSend(url, method, body) {
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await readJson(res);
  if (!res.ok) {
    const err = new Error((data && data.error) || `The request failed (HTTP ${res.status})`);
    err.status = res.status;
    err.body = data || {};
    throw err;
  }
  return data || {};
}

function queryString(params) {
  return Object.entries(params)
    .filter(([, v]) => v !== '' && v !== null && v !== undefined)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
    .join('&');
}

// Downloads a CSV through fetch, so a refusal or an expired session is reported in the app
// instead of replacing the page with a raw error.
async function downloadCsv(url, fallbackName, notify) {
  try {
    const res = await fetch(url);
    if (!res.ok) {
      notify(await errorMessage(res, 'The export failed'), 'error');
      return false;
    }
    const blob = await res.blob();
    const match = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') || '');
    const name = match ? match[1] : fallbackName;
    const link = document.createElement('a');
    const objectUrl = URL.createObjectURL(blob);
    link.href = objectUrl;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    notify(`Downloaded ${name}`);
    return true;
  } catch (err) {
    notify('The export could not be completed. Check the connection and try again.', 'error');
    return false;
  }
}

const inputClass = 'w-full bg-slate-50 border border-slate-300 rounded-lg px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-brand-600';
const selectClass = 'bg-white border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs text-slate-700 focus:outline-none focus:ring-2 focus:ring-brand-600';

// ---- Change password (own account) ------------------------------------------
function ChangePasswordForm({ forced, onDone, onCancel }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving, savingRef] = useLoadingFlag();

  const submit = async (e) => {
    e.preventDefault();
    if (savingRef.current) return;
    if (!current) return setError('Enter your current password.');
    if (next.length < 10) return setError('The new password must be at least 10 characters long.');
    if (next !== confirm) return setError('The new password and its confirmation do not match.');
    if (next === current) return setError('The new password must be different from the current one.');
    setSaving(true);
    setError('');
    try {
      await apiSend('/api/auth/change-password', 'POST', { current_password: current, new_password: next });
      onDone();
    } catch (err) {
      setError(err.message);
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="p-5 space-y-4 text-xs" noValidate data-testid="change-password-form">
      {forced && (
        <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800" role="status">
          Your password was set by an administrator. Choose a new password to continue.
        </div>
      )}
      <InlineError>{error}</InlineError>
      <div>
        <label htmlFor="cp-current" className="block font-bold text-slate-700 mb-1">{forced ? 'Temporary password' : 'Current password'}</label>
        <input id="cp-current" type="password" autoComplete="current-password" maxLength={128} value={current}
               onChange={(e) => setCurrent(e.target.value)} className={inputClass} autoFocus />
      </div>
      <div>
        <label htmlFor="cp-new" className="block font-bold text-slate-700 mb-1">New password</label>
        <input id="cp-new" type="password" autoComplete="new-password" maxLength={128} value={next}
               onChange={(e) => setNext(e.target.value)} className={inputClass} />
        <p className="mt-1 text-[11px] text-slate-500">At least 10 characters. Other devices you are signed in on will be signed out.</p>
      </div>
      <div>
        <label htmlFor="cp-confirm" className="block font-bold text-slate-700 mb-1">Confirm new password</label>
        <input id="cp-confirm" type="password" autoComplete="new-password" maxLength={128} value={confirm}
               onChange={(e) => setConfirm(e.target.value)} className={inputClass} />
      </div>
      <div className="flex items-center justify-end gap-2 pt-1">
        {onCancel && <button type="button" onClick={onCancel} className="px-3 py-2 rounded-lg border border-slate-300 text-slate-700 font-semibold hover:bg-slate-50">Cancel</button>}
        <button type="submit" disabled={saving} data-testid="change-password-submit"
                className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 text-white font-semibold disabled:opacity-60">
          {saving ? 'Saving...' : 'Change password'}
        </button>
      </div>
    </form>
  );
}

// Shown instead of the application while an administrator-set password is still in use.
function ChangePasswordPage({ user, onChanged, onSignOut }) {
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 p-4">
      <div className="w-full max-w-sm bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden" data-testid="forced-password-change">
        <div className="px-5 py-4 border-b border-slate-100">
          <h1 className="text-sm font-bold text-slate-900">Choose a new password</h1>
          <p className="text-[11px] text-slate-500">Signed in as {user.name}</p>
        </div>
        <ChangePasswordForm forced onDone={onChanged} />
        <div className="px-5 pb-4 text-center">
          <button onClick={onSignOut} className="text-[11px] text-slate-500 hover:text-slate-800 underline">Sign out</button>
        </div>
      </div>
    </div>
  );
}

// ---- Notifications page --------------------------------------------------------
const NOTIFICATION_TABS = [
  { id: 'reminders', label: 'Reminders', categories: ['DEADLINE', 'RENEWAL'] },
  { id: 'messages', label: 'Messages', categories: ['WORKFLOW', 'SUMMARY', 'ACCOUNT'] },
];
const NOTIFICATION_FETCH_SIZE = 100;
const REMINDER_KIND_WORD = { DUE_DATE: 'Due', RENEWAL_DUE: 'Renewal due', VALIDITY_EXPIRY: 'Expires' };
const UNFILED_STATUSES = ['Draft', 'Documents Pending', 'Ready for Submission'];

// Red is kept for what needs action now (overdue, expired, urgent); everything else is blue or neutral.
const NOTIFICATION_TONES = {
  urgent: { bar: 'bg-rose-600', dot: 'bg-rose-600', text: 'text-rose-700' },
  soon: { bar: 'bg-blue-600', dot: 'bg-blue-600', text: 'text-blue-700' },
  later: { bar: 'bg-slate-300', dot: 'bg-slate-400', text: 'text-slate-500' },
};

const REMINDER_GROUPS = [
  { id: 'expired', label: 'Expired — validity ended', tone: 'urgent' },
  { id: 'overdue', label: 'Overdue — deadline missed', tone: 'urgent' },
  { id: 'week', label: 'Due this week', tone: 'soon' },
  { id: 'month', label: 'Due this month', tone: 'later' },
  { id: 'later', label: 'Later', tone: 'later' },
];
const MESSAGE_GROUPS = [
  { id: 'urgent', label: 'Needs your attention', tone: 'urgent' },
  { id: 'today', label: 'Today', tone: 'soon' },
  { id: 'week', label: 'Earlier this week', tone: 'later' },
  { id: 'older', label: 'Older', tone: 'later' },
];
const REMINDER_RANGES = [
  { id: 'all', label: 'Any date' },
  { id: 'expired', label: 'Expired', groups: ['expired'] },
  { id: 'overdue', label: 'Overdue', groups: ['overdue'] },
  { id: 'week', label: 'Due this week', groups: ['week'] },
  { id: 'month', label: 'Due this month', groups: ['week', 'month'] },
  { id: 'later', label: 'Later', groups: ['later'] },
];
const MESSAGE_RANGES = [
  { id: 'all', label: 'Any time' },
  { id: 'today', label: 'Today', groups: ['today'] },
  { id: 'week', label: 'This week', groups: ['today', 'week'] },
];

const isReminderNotification = (n) => !!(n && n.reminder_type && n.target_date);

/** Prefer approval + project in the title; rewrite older code-based titles when we have names. */
function notificationDisplayTitle(n) {
  if (!n) return '';
  const title = n.title || '';
  const approval = n.approval_type;
  const project = n.project_name;
  if (approval && n.approval_code && title.includes(n.approval_code)) {
    const names = project ? `${approval} — ${project}` : approval;
    return title.replace(n.approval_code, names);
  }
  return title;
}

/** One short line that says what the notification is about; the full text is one click away. */
function notificationSubject(n) {
  if (isReminderNotification(n) && n.approval_type) {
    const what = n.reminder_type === 'RENEWAL_DUE' ? `${n.approval_type} renewal`
      : n.reminder_type === 'VALIDITY_EXPIRY' ? `${n.approval_type} validity` : n.approval_type;
    return n.project_name ? `${what} — ${n.project_name}` : what;
  }
  return notificationDisplayTitle(n);
}

/** "Overdue 3d", "Due in 7d", "Expires today" from the reminder's date, counted from today. */
function reminderWhen(n) {
  const days = daysFromToday(n.target_date);
  if (days == null) return { days: null, text: '' };
  if (days < 0) return { days, text: `${n.reminder_type === 'VALIDITY_EXPIRY' ? 'Expired' : 'Overdue'} ${-days}d` };
  const word = REMINDER_KIND_WORD[n.reminder_type] || 'Due';
  return { days, text: days === 0 ? `${word} today` : `${word} in ${days}d` };
}

function notificationTone(n) {
  if (isReminderNotification(n)) {
    const { days } = reminderWhen(n);
    if (n.type === 'URGENT' || (days != null && days < 0)) return 'urgent';
    return days != null && days <= 7 ? 'soon' : 'later';
  }
  return n.type === 'URGENT' ? 'urgent' : 'later';
}

function notificationGroupOf(n) {
  if (isReminderNotification(n)) {
    const { days } = reminderWhen(n);
    if (days == null || days > 30) return 'later';
    if (days < 0) return n.reminder_type === 'VALIDITY_EXPIRY' ? 'expired' : 'overdue';
    return days <= 7 ? 'week' : 'month';
  }
  if (n.type === 'URGENT' && !n.is_read) return 'urgent';
  return messageAgeGroup(n);
}

function messageAgeGroup(n) {
  const age = -(daysFromToday(String(n.created_at || '').slice(0, 10)) ?? 999);
  if (age <= 0) return 'today';
  return age <= 7 ? 'week' : 'older';
}

/** Keeps the newest reminder per approval and date stream (an "overdue" notice replaces the
 *  earlier "due in 7 days" one). Drops reminders the approval's current status has made moot:
 *  a due date once the application is filed, and a renewal due date once the certificate has
 *  expired (the expiry reminder covers it). */
function collapseReminders(list) {
  const kept = new Map();
  const out = [];
  for (const n of list) {
    if (!isReminderNotification(n)) { out.push(n); continue; }
    if (n.reminder_type === 'DUE_DATE' && n.approval_status && !UNFILED_STATUSES.includes(n.approval_status)) continue;
    if (n.reminder_type === 'RENEWAL_DUE' && n.approval_status === 'Expired') continue;
    const key = n.approval_id ? `${n.approval_id}|${n.reminder_type}` : `id:${n.id}`;
    const first = kept.get(key);
    if (first) {
      first.olderIds.push(n.id);
      if (!n.is_read) first.olderUnreadIds.push(n.id);
      continue;
    }
    const row = { ...n, olderIds: [], olderUnreadIds: [] };
    kept.set(key, row);
    out.push(row);
  }
  return out;
}

const shortDay = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
  return m ? `${m[3]}/${m[2]}` : '';
};
const shortTime = (ts) => {
  const m = /[ T](\d{2}:\d{2})/.exec(String(ts || ''));
  return m ? m[1] : '';
};

function NotificationRowMenu({ n, open, onToggle, onRead, onUnread, onRemove, onOpenDetails }) {
  const item = 'block w-full text-left px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50';
  return (
    <div className="relative shrink-0" onClick={(e) => e.stopPropagation()}>
      <button type="button" onClick={onToggle} aria-label="More actions" aria-expanded={open} data-testid="notif-menu"
              className="w-8 h-8 rounded-md flex items-center justify-center text-slate-500 hover:bg-slate-100 hover:text-slate-900">
        <svg viewBox="0 0 24 24" className="w-4 h-4" fill="currentColor" aria-hidden="true">
          <circle cx="12" cy="5" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="12" cy="19" r="1.8" />
        </svg>
      </button>
      {open && (
        <div className="absolute right-0 top-9 z-20 w-40 bg-white rounded-lg border border-slate-200 shadow-lg py-1" role="menu">
          {(n.approval_id || n.project_id) && (
            <button type="button" className={item} onClick={onOpenDetails} data-testid="notif-open">Open details</button>
          )}
          {n.is_read
            ? <button type="button" className={item} onClick={onUnread} data-testid="notif-mark-unread">Mark unread</button>
            : <button type="button" className={item} onClick={onRead} data-testid="notif-mark-read">Mark read</button>}
          <button type="button" className={item} onClick={onRemove} data-testid="notif-dismiss">Remove</button>
        </div>
      )}
    </div>
  );
}

function NotificationsView({ syncVersion, onChanged, onOpen, showToast }) {
  const [tab, setTab] = useState('reminders');
  const [range, setRange] = useState('all');
  const [readFilter, setReadFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [searchText, setSearchText] = useState('');
  const [pages, setPages] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [menuFor, setMenuFor] = useState(null);
  const [showPrefs, setShowPrefs] = useState(false);
  const [prefs, setPrefs] = useState(null);

  const tabDef = NOTIFICATION_TABS.find(t => t.id === tab);

  useEffect(() => {
    let ignore = false;
    setLoading(true);
    const requests = Array.from({ length: pages }, (_, i) => apiGet(`/api/notifications?${queryString({
      limit: NOTIFICATION_FETCH_SIZE, offset: i * NOTIFICATION_FETCH_SIZE, category: tabDef.categories.join(','),
      filter: readFilter === 'unread' ? 'unread' : '', q: search
    })}`));
    Promise.all(requests)
      .then(results => {
        if (ignore) return;
        const seen = new Set();
        const notifications = results.flatMap(d => d.notifications).filter(n => !seen.has(n.id) && seen.add(n.id));
        const last = results[results.length - 1];
        setData({ ...last, notifications });
        setError(null);
        setLoading(false);
      })
      .catch(err => {
        if (ignore) return;
        setError(err.message);
        setLoading(false);
      });
    return () => { ignore = true; };
  }, [tab, readFilter, search, pages, reload, syncVersion]);

  useEffect(() => {
    if (!showPrefs) return;
    let ignore = false;
    apiGet('/api/notifications/preferences')
      .then(d => { if (!ignore) setPrefs(d); })
      .catch(err => { if (!ignore) showToast(`Could not load preferences: ${err.message}`, 'error'); });
    return () => { ignore = true; };
  }, [showPrefs]);

  useEffect(() => {
    if (menuFor == null) return;
    const close = () => setMenuFor(null);
    document.addEventListener('click', close);
    return () => document.removeEventListener('click', close);
  }, [menuFor]);

  const refresh = () => { setReload(r => r + 1); onChanged(); };
  const act = async (fn, failure) => {
    setMenuFor(null);
    try { await fn(); refresh(); } catch (err) { showToast(err.message || failure, 'error'); }
  };
  const readIds = (ids) => Promise.all(ids.map(id => apiSend(`/api/notifications/${id}/read`, 'PATCH')));
  const markRead = (n) => act(() => readIds([n.id, ...(n.olderUnreadIds || [])]), 'Could not mark it as read');
  const markUnread = (n) => act(() => apiSend(`/api/notifications/${n.id}/unread`, 'PATCH'), 'Could not mark it as unread');
  const dismiss = (n) => act(() => Promise.all([n.id, ...(n.olderIds || [])].map(id => apiSend(`/api/notifications/${id}`, 'DELETE'))),
    'Could not remove it');
  const markAll = () => act(() => apiSend('/api/notifications/mark-all-read', 'POST'), 'Could not mark all as read');
  const clearRead = () => act(async () => {
    const res = await apiSend('/api/notifications/clear-read', 'POST');
    showToast(res.cleared ? `Removed ${res.cleared} read notification${res.cleared === 1 ? '' : 's'}.` : 'There are no read notifications to remove.');
  }, 'Could not remove read notifications');
  const openRow = async (n) => {
    setMenuFor(null);
    if (n.olderUnreadIds && n.olderUnreadIds.length) {
      try { await readIds(n.olderUnreadIds); } catch (err) { /* opening matters more than the older copies */ }
    }
    if (n.approval_id || n.project_id) onOpen(n);
    else if (!n.is_read) markRead(n);
  };

  const togglePref = async (cat, enabled) => {
    try {
      const res = await apiSend('/api/notifications/preferences', 'PUT', { preferences: { [cat]: enabled } });
      setPrefs(res);
      refresh();
    } catch (err) {
      showToast(err.message || 'Could not save the preference', 'error');
    }
  };

  const switchTab = (id) => { setTab(id); setRange('all'); setPages(1); setMenuFor(null); };
  const byCategory = (data && data.unread_by_category) || {};
  const unreadIn = (t) => t.categories.reduce((sum, c) => sum + (byCategory[c] || 0), 0);
  const groups = tab === 'reminders' ? REMINDER_GROUPS : MESSAGE_GROUPS;
  const ranges = tab === 'reminders' ? REMINDER_RANGES : MESSAGE_RANGES;
  const rangeDef = ranges.find(r => r.id === range) || ranges[0];
  const rows = data ? collapseReminders(data.notifications) : [];
  const visible = rows.filter(n => !rangeDef.groups
    || rangeDef.groups.includes(isReminderNotification(n) ? notificationGroupOf(n) : messageAgeGroup(n)));
  const filtered = !!(search || readFilter !== 'all' || range !== 'all');

  return (
    <div className="space-y-5 max-w-4xl" data-testid="notifications-page">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">Notifications</h1>
          <p className="text-xs text-slate-500 mt-0.5">Click any line to open the full approval.</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <button onClick={markAll} data-testid="notif-mark-all"
                  className="px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-semibold">Mark all read</button>
          <button onClick={clearRead} data-testid="notif-clear-read" title="Remove the notifications you have already read from your inbox"
                  className="px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-lg text-xs font-semibold">Clear read</button>
          <button onClick={() => setShowPrefs(v => !v)} data-testid="notif-prefs-toggle"
                  className={`px-3 py-1.5 border rounded-lg text-xs font-semibold ${showPrefs ? 'bg-slate-900 text-white border-slate-900' : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-50'}`}>
            Preferences
          </button>
        </div>
      </div>

      {showPrefs && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-3" data-testid="notif-prefs">
          <div>
            <h3 className={sectionTitleClass}>What do you want to be notified about?</h3>
            <p className="text-[11px] text-slate-500">
              A switched-off kind is hidden from your bell and your unread count, never deleted. Urgent alerts (overdue and expired) are always shown.
            </p>
          </div>
          {!prefs ? <div className="text-xs text-slate-500">Loading...</div> : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {prefs.preferences.map(p => (
                <label key={p.category} className="flex items-start gap-3 p-3 rounded-lg border border-slate-200 hover:bg-slate-50 cursor-pointer">
                  <input type="checkbox" checked={p.enabled} onChange={(e) => togglePref(p.category, e.target.checked)}
                         className="mt-0.5" data-testid={`notif-pref-${p.category}`} />
                  <span>
                    <span className="block text-xs font-bold text-slate-800">{p.label}</span>
                    <span className="block text-[11px] text-slate-500">{p.description}</span>
                  </span>
                </label>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex items-center gap-6 border-b border-slate-200" role="tablist">
        {NOTIFICATION_TABS.map(t => {
          const active = t.id === tab;
          const unread = unreadIn(t);
          return (
            <button key={t.id} role="tab" aria-selected={active} onClick={() => switchTab(t.id)} data-testid={`notif-tab-${t.id}`}
                    className={`-mb-px pb-2.5 px-1 text-sm font-semibold border-b-2 flex items-center gap-2 transition ${active ? 'border-blue-600 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
              {t.label}
              {unread > 0 && (
                <span className={`min-w-[1.25rem] px-1.5 rounded-full text-[10px] font-bold ${active ? 'bg-blue-600 text-white' : 'bg-slate-200 text-slate-700'}`}>{unread}</span>
              )}
            </button>
          );
        })}
      </div>

      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <h2 className="text-lg font-semibold text-slate-900">Your {tabDef.label.toLowerCase()}</h2>
        <div className="flex items-center gap-2 flex-wrap">
          <label className="text-xs text-slate-600" htmlFor="notif-range">Showing {tab === 'reminders' ? 'reminders' : 'messages'} for</label>
          <select id="notif-range" value={range} onChange={(e) => setRange(e.target.value)} className={selectClass} data-testid="notif-range-filter">
            {ranges.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
          <select value={readFilter} onChange={(e) => { setReadFilter(e.target.value); setPages(1); }} className={selectClass}
                  aria-label="Read or unread" data-testid="notif-read-filter">
            <option value="all">Read & unread</option>
            <option value="unread">Unread only</option>
          </select>
          <form onSubmit={(e) => { e.preventDefault(); setSearch(searchText.trim()); setPages(1); }}>
            <input type="search" value={searchText} onChange={(e) => setSearchText(e.target.value)} placeholder="Search approval or project"
                   className={`${selectClass} w-48`} data-testid="notif-search" />
          </form>
          {filtered && (
            <button type="button" onClick={() => { setSearch(''); setSearchText(''); setReadFilter('all'); setRange('all'); setPages(1); }}
                    className="text-xs text-slate-500 underline">Reset</button>
          )}
        </div>
      </div>

      {error ? (
        <div className="p-6 text-center text-xs text-rose-700" role="alert">Could not load notifications: {error}</div>
      ) : !data ? (
        <div className="p-8 text-center text-xs text-slate-500">Loading notifications...</div>
      ) : visible.length === 0 ? (
        <div className="p-8 text-center text-xs text-slate-400 bg-white rounded-xl border border-slate-200" data-testid="notif-empty">
          {filtered ? 'Nothing matches these filters.' : `No ${tab === 'reminders' ? 'reminders' : 'messages'}.`}
        </div>
      ) : (
        <div className={`space-y-6 ${loading ? 'opacity-60' : ''}`}>
          {groups.map(g => {
            const inGroup = visible.filter(n => notificationGroupOf(n) === g.id);
            if (inGroup.length === 0) return null;
            const groupTone = NOTIFICATION_TONES[g.tone];
            return (
              <section key={g.id} data-testid={`notif-group-${g.id}`}>
                <div className="flex items-center gap-2 mb-2">
                  <span className={`w-2 h-2 rounded-full ${groupTone.dot}`} aria-hidden="true"></span>
                  <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-700">{g.label}</h3>
                  <span className="text-[11px] text-slate-400">{inGroup.length}</span>
                </div>
                <div className="space-y-2">
                  {inGroup.map(n => {
                    const reminder = isReminderNotification(n);
                    const tone = NOTIFICATION_TONES[notificationTone(n)];
                    const when = reminder ? reminderWhen(n).text : shortTime(n.created_at);
                    return (
                      <div key={n.id} role="button" tabIndex={0} data-testid="notif-row" data-read={n.is_read ? 'true' : 'false'}
                           onClick={() => openRow(n)}
                           onKeyDown={(e) => { if (e.key === 'Enter') openRow(n); }}
                           title={n.message}
                           className="flex items-stretch bg-white rounded-lg border border-slate-200 shadow-sm hover:border-slate-300 hover:shadow cursor-pointer focus:outline-none focus:ring-2 focus:ring-blue-500">
                        <span className={`w-1.5 shrink-0 rounded-l-lg ${tone.bar}`} aria-hidden="true"></span>
                        <div className="flex-1 flex items-center gap-4 pl-4 pr-2 py-2.5 min-w-0">
                          <span className="w-12 shrink-0 text-[13px] font-bold text-slate-900 tabular-nums">
                            {shortDay(reminder ? n.target_date : n.created_at)}
                          </span>
                          <span className={`w-24 shrink-0 text-[12px] font-semibold ${reminder ? tone.text : 'text-slate-400'}`}>{when}</span>
                          <span className={`flex-1 min-w-0 truncate text-[13px] ${n.is_read ? 'font-medium text-slate-600' : 'font-bold text-slate-900'}`}>
                            {notificationSubject(n)}
                          </span>
                          {!n.is_read && <span className="w-2 h-2 rounded-full bg-blue-600 shrink-0" title="Unread"></span>}
                          <NotificationRowMenu
                            n={n}
                            open={menuFor === n.id}
                            onToggle={() => setMenuFor(menuFor === n.id ? null : n.id)}
                            onOpenDetails={() => openRow(n)}
                            onRead={() => markRead(n)}
                            onUnread={() => markUnread(n)}
                            onRemove={() => dismiss(n)}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {data && (
        <div className="flex items-center justify-between text-xs text-slate-500 pt-1">
          <span data-testid="notif-range">{visible.length} {tab === 'reminders' ? 'reminder' : 'message'}{visible.length === 1 ? '' : 's'}</span>
          {data.has_more && (
            <button onClick={() => setPages(p => p + 1)} data-testid="notif-next"
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 font-semibold hover:bg-slate-50">Show older</button>
          )}
        </div>
      )}
    </div>
  );
}

// ---- Audit history ---------------------------------------------------------------
const AUDIT_CATEGORY_STYLE = {
  AUTH: 'bg-purple-100 text-purple-800', USER: 'bg-rose-100 text-rose-800', APPROVAL: 'bg-blue-100 text-blue-800',
  DOCUMENT: 'bg-amber-100 text-amber-800', PROJECT: 'bg-emerald-100 text-emerald-800',
  REPORT: 'bg-slate-200 text-slate-700', SYSTEM: 'bg-zinc-200 text-zinc-700'
};
const AUDIT_PAGE_SIZE = 25;

function AuditView({ currentUser, syncVersion, showToast }) {
  const blank = { category: '', action: '', actor_id: '', q: '', from: '', to: '' };
  const [filters, setFilters] = useState(blank);
  const [draft, setDraft] = useState(blank);
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [facets, setFacets] = useState({ categories: [], actions: [], actors: [] });
  const [expanded, setExpanded] = useState(null);

  useEffect(() => {
    let ignore = false;
    setLoading(true);
    apiGet(`/api/audit?${queryString({ ...filters, page, page_size: AUDIT_PAGE_SIZE })}`)
      .then(d => {
        if (ignore) return;
        setData(d);
        setFacets(d.facets);
        if (d.page !== page) setPage(d.page);
        setError(null);
        setLoading(false);
      })
      .catch(err => {
        if (ignore) return;
        setError(err.message);
        setLoading(false);
      });
    return () => { ignore = true; };
  }, [filters, page, syncVersion]);

  const apply = (e) => {
    e.preventDefault();
    if (draft.from && draft.to && draft.from > draft.to) {
      showToast('The "from" date must not be after the "to" date.', 'error');
      return;
    }
    setFilters(draft);
    setPage(1);
  };
  const reset = () => { setDraft(blank); setFilters(blank); setPage(1); };
  const exportCsv = async () => {
    if (exporting) return;
    setExporting(true);
    await downloadCsv(`/api/audit/export?${queryString(filters)}`, 'Audit_History.csv', showToast);
    setExporting(false);
    setPage(1);                       // the export is itself an event; show it at the top
    setFilters({ ...filters });
  };
  const set = (field) => (e) => setDraft({ ...draft, [field]: e.target.value });
  const subject = (ev) => ev.approval_code || ev.project_name || ev.entity_label || '';

  return (
    <div className="space-y-5" data-testid="audit-page">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-slate-200">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Audit History</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Who did what, and when. Entries cannot be edited or deleted.
            {isManagerUser(currentUser)
              ? ' You can see every kind of event, including sign-ins and user management.'
              : ' You can see approval, document, project, report and system events.'}
          </p>
        </div>
        <button onClick={exportCsv} disabled={exporting} data-testid="audit-export"
                className="flex items-center gap-2 px-4 py-2 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white rounded-lg text-xs font-bold shadow">
          <Icon name="download" className="w-4 h-4" />
          <span>{exporting ? 'Exporting...' : 'Export to CSV'}</span>
        </button>
      </div>

      <form onSubmit={apply} className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-3 text-xs" data-testid="audit-filters">
        <label className="space-y-1"><span className="block font-bold text-slate-600">Category</span>
          <select value={draft.category} onChange={set('category')} className={`${selectClass} w-full`} data-testid="audit-category">
            <option value="">All categories</option>
            {facets.categories.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Action</span>
          <select value={draft.action} onChange={set('action')} className={`${selectClass} w-full`} data-testid="audit-action">
            <option value="">All actions</option>
            {facets.actions.map(a => <option key={a} value={a}>{a.replace(/_/g, ' ')}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Person</span>
          <select value={draft.actor_id} onChange={set('actor_id')} className={`${selectClass} w-full`} data-testid="audit-actor">
            <option value="">Everyone</option>
            {facets.actors.filter(a => a.id).map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">From</span>
          <input type="date" value={draft.from} onChange={set('from')} className={`${selectClass} w-full`} data-testid="audit-from" /></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">To</span>
          <input type="date" value={draft.to} onChange={set('to')} className={`${selectClass} w-full`} data-testid="audit-to" /></label>
        <label className="space-y-1"><span className="block font-bold text-slate-600">Search</span>
          <input type="text" value={draft.q} onChange={set('q')} placeholder="Approval, project, text..." className={`${selectClass} w-full`} data-testid="audit-search" /></label>
        <div className="md:col-span-3 lg:col-span-6 flex items-center gap-3">
          <button type="submit" className="px-4 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded-lg font-semibold" data-testid="audit-apply">Apply filters</button>
          <button type="button" onClick={reset} className="text-slate-500 underline" data-testid="audit-reset">Reset</button>
        </div>
      </form>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        {error ? (
          <div className="p-6 text-center text-xs text-rose-700" role="alert">Could not load the audit history: {error}</div>
        ) : !data ? (
          <div className="p-8 text-center text-xs text-slate-500">Loading audit history...</div>
        ) : data.events.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400" data-testid="audit-empty">No audit events match these filters.</div>
        ) : (
          <div className={`overflow-x-auto ${loading ? 'opacity-60' : ''}`}>
            <table className="cscd-table text-left text-xs">
              <thead>
                <tr className={tableHeaderClass}>
                  <th className={`${tableThClass} whitespace-nowrap`}>When</th>
                  <th className={tableThClass}>Who</th>
                  <th className={tableThClass}>Category</th>
                  <th className={tableThClass}>Action</th>
                  <th className={tableThClass}>Subject</th>
                  <th className={tableThClass}>Details</th>
                </tr>
              </thead>
              <tbody className={tableBodyClass}>
                {data.events.map(ev => (
                  <tr key={ev.id} className={`${tableRowClass} align-top cursor-pointer`} data-testid="audit-row"
                      onClick={() => setExpanded(expanded === ev.id ? null : ev.id)}>
                    <td className={`py-3 px-3 whitespace-nowrap ${recordDateClass}`}>{formatStamp(ev.occurred_at)}</td>
                    <td className="py-3 px-3">
                      <div className={`${recordTitleClass} !text-[12px]`}>{ev.actor_name}</div>
                      <div className="text-[11px] font-semibold text-slate-600">{ev.actor_role}</div>
                    </td>
                    <td className="py-3 px-3"><span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${AUDIT_CATEGORY_STYLE[ev.category] || 'bg-slate-100 text-slate-700'}`}>{ev.category}</span></td>
                    <td className={`py-3 px-3 ${recordDateMutedClass}`}>{ev.action_type.replace(/_/g, ' ')}</td>
                    <td className="py-3 px-3 text-slate-800 font-semibold">{subject(ev)}</td>
                    <td className="py-3 px-3 text-slate-700 font-medium max-w-md">
                      <div className={expanded === ev.id ? '' : 'line-clamp-2'}>{ev.summary}</div>
                      {(ev.old_value || ev.new_value) && (
                        <div className="mt-1 text-[10px] text-slate-500">
                          <span className="line-through">{ev.old_value || '-'}</span> <span aria-hidden="true">&rarr;</span> <strong>{ev.new_value || '-'}</strong>
                        </div>
                      )}
                      {expanded === ev.id && ev.ip_address && <div className="mt-1 text-[10px] text-slate-400 font-mono">From {ev.ip_address}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > 0 && (
          <div className="p-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
            <span data-testid="audit-range">
              Showing {(data.page - 1) * data.page_size + 1}-{(data.page - 1) * data.page_size + data.events.length} of {data.total} event{data.total === 1 ? '' : 's'}
            </span>
            <div className="flex items-center gap-2">
              <button disabled={data.page <= 1} onClick={() => setPage(data.page - 1)} data-testid="audit-prev"
                      className="px-3 py-1 rounded border border-slate-300 bg-white disabled:opacity-40">Previous</button>
              <span>Page {data.page} of {data.pages}</span>
              <button disabled={data.page >= data.pages} onClick={() => setPage(data.page + 1)} data-testid="audit-next"
                      className="px-3 py-1 rounded border border-slate-300 bg-white disabled:opacity-40">Next</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ---- User management (Legal Manager) ---------------------------------------------------------
// Shows a one-time password exactly once; it is never stored or shown again.
function TemporaryPasswordModal({ result, onClose }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(result.temporary_password); setCopied(true); } catch (_) { /* select it by hand */ }
  };
  return (
    <ModalShell title={result.title} subtitle={result.subtitle} onClose={onClose}>
      <div className="p-5 space-y-4 text-xs" data-testid="temp-password-modal">
        <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-900">
          This one-time password is shown <strong>only now</strong>. Give it to the person securely.
          They must choose their own password the first time they sign in.
        </div>
        <div className="grid grid-cols-[6rem,1fr] gap-y-2 gap-x-3 items-center">
          <span className="font-bold text-slate-600">Username</span>
          <span className="font-mono text-slate-900" data-testid="temp-username">{result.username}</span>
          <span className="font-bold text-slate-600">One-time password</span>
          <span className="font-mono text-base font-bold text-slate-900 select-all" data-testid="temp-password">{result.temporary_password}</span>
        </div>
        <div className="flex items-center justify-end gap-2">
          <button onClick={copy} className="px-3 py-2 rounded-lg border border-slate-300 font-semibold text-slate-700 hover:bg-slate-50">{copied ? 'Copied' : 'Copy password'}</button>
          <button onClick={onClose} className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 text-white font-semibold" data-testid="temp-password-done">I have noted it</button>
        </div>
      </div>
    </ModalShell>
  );
}

// What to do with someone's open approvals: pick a person to take them over, or leave them unassigned.
function OpenApprovalsChoice({ user, users, count, choice, setChoice, reason }) {
  const candidates = users.filter(u => u.active && u.id !== user.id && CASE_WORKER_ROLES.includes(u.role));
  return (
    <div className="p-3 rounded-lg border border-amber-300 bg-amber-50 space-y-2" data-testid="open-approvals-choice">
      <p className="text-amber-900">
        <strong>{user.name}</strong> still has <strong>{count}</strong> open approval{count === 1 ? '' : 's'}. {reason} Choose what happens to them:
      </p>
      <label className="flex items-center gap-2">
        <input type="radio" name="open-choice" checked={choice.mode === 'reassign'} onChange={() => setChoice({ ...choice, mode: 'reassign' })} />
        <span>Reassign to</span>
        <select value={choice.to} onChange={(e) => setChoice({ mode: 'reassign', to: e.target.value })} className={selectClass} data-testid="reassign-to">
          <option value="">Choose a person...</option>
          {candidates.map(u => <option key={u.id} value={u.id}>{u.name} ({u.role})</option>)}
        </select>
      </label>
      <label className="flex items-center gap-2">
        <input type="radio" name="open-choice" checked={choice.mode === 'unassign'} onChange={() => setChoice({ ...choice, mode: 'unassign' })} data-testid="unassign-radio" />
        <span>Leave them unassigned (a manager can assign them later)</span>
      </label>
    </div>
  );
}

function choicePayload(choice) {
  if (choice.mode === 'reassign' && choice.to) return { reassign_to_id: parseInt(choice.to, 10) };
  if (choice.mode === 'unassign') return { unassign: true };
  return null;
}

function UserFormModal({ user, users, onClose, onSaved, showToast }) {
  const editing = !!user;
  const [form, setForm] = useState({
    name: user ? user.name : '', email: user ? user.email : '', role: user ? user.role : 'Legal Executive',
    department: user ? (user.department || '') : 'Legal & Regulatory Compliance', phone: user ? (user.phone || '') : '',
    makeLogin: false, username: ''
  });
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [needsChoice, setNeedsChoice] = useState(null);
  const [choice, setChoice] = useState({ mode: '', to: '' });
  const [saving, setSaving, savingRef] = useLoadingFlag();
  const [cityHubs, setCityHubs] = useState([]);
  const [selectedHubIds, setSelectedHubIds] = useState([]);
  const [locationsLoaded, setLocationsLoaded] = useState(false);
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  // Every role is location-scoped, Legal Managers included.
  const showLocationAssign = true;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const hubsRes = await apiGet('/api/locations?hubs=1');
        const hubs = (hubsRes && (hubsRes.hubs || hubsRes.locations)) || [];
        if (cancelled) return;
        setCityHubs(hubs);
        if (editing && user && user.id) {
          const locRes = await apiGet(`/api/users/${user.id}/locations`);
          if (cancelled) return;
          const assigned = new Set(locRes.location_ids || []);
          const groups = new Set((locRes.locations || []).map(l => l.city_group).filter(Boolean));
          // Hub checked if the hub id is assigned or any site in that city is assigned.
          setSelectedHubIds(hubs.filter(h =>
            assigned.has(h.id) || groups.has(h.city_group) || groups.has(h.code)
          ).map(h => h.id));
        } else {
          // Default a new user to the city being viewed, else the creator's only city, else none.
          const viewing = activeCityScope && hubs.find(h => h.code === activeCityScope);
          setSelectedHubIds(viewing ? [viewing.id] : (hubs.length === 1 ? [hubs[0].id] : []));
        }
        setLocationsLoaded(true);
      } catch (err) {
        console.error(err);
        if (!cancelled) setLocationsLoaded(true);
      }
    })();
    return () => { cancelled = true; };
  }, [editing, user && user.id]);

  const toggleHub = (hubId) => {
    setSelectedHubIds(prev => prev.includes(hubId) ? prev.filter(id => id !== hubId) : [...prev, hubId]);
  };

  const saveLocations = async (userId) => {
    if (!showLocationAssign) return;
    await apiSend(`/api/users/${userId}/locations`, 'PUT', { location_ids: selectedHubIds });
  };

  const submit = async (e) => {
    e.preventDefault();
    if (savingRef.current) return;
    setErrors({});
    setFormError('');
    if (showLocationAssign && locationsLoaded && selectedHubIds.length === 0) {
      setFormError('Assign at least one city. People only see projects and approvals in the cities assigned to them.');
      return;
    }
    setSaving(true);
    try {
      if (editing) {
        const body = { name: form.name, email: form.email, role: form.role, department: form.department, phone: form.phone };
        if (needsChoice) {
          const extra = choicePayload(choice);
          if (!extra) { setFormError('Choose who takes over the open approvals, or leave them unassigned.'); setSaving(false); return; }
          Object.assign(body, extra);
        }
        const res = await apiSend(`/api/users/${user.id}`, 'PATCH', body);
        await saveLocations(user.id);
        showToast(res.message || 'User updated.');
        onSaved();
      } else {
        const body = { name: form.name, email: form.email, role: form.role, department: form.department, phone: form.phone };
        if (form.makeLogin) body.username = form.username;
        const res = await apiSend('/api/users', 'POST', body);
        if (res && res.id) await saveLocations(res.id);
        onSaved(res.temporary_password ? {
          title: 'Sign-in created', subtitle: form.name, username: res.username, temporary_password: res.temporary_password
        } : null);
        showToast(`${form.name} was added.`);
      }
    } catch (err) {
      if (err.status === 409 && err.body && err.body.code === 'open_approvals') {
        setNeedsChoice(err.body.open_approvals);
        setChoice({ mode: 'reassign', to: '' });
        setFormError(err.message);
      } else {
        setErrors((err.body && err.body.field_errors) || {});
        setFormError(err.message);
      }
      setSaving(false);
    }
  };

  const field = (id, label, input, required) => (
    <ProjectField label={label} required={required} error={errors[id]} htmlFor={`user-${id}`}>{input}</ProjectField>
  );

  return (
    <ModalShell title={editing ? 'Edit user' : 'Add user'} subtitle={editing ? `USR-${user.id}` : 'Legal department personnel'} onClose={onClose}>
      <form onSubmit={submit} className="p-5 space-y-4 text-xs" noValidate data-testid="user-form">
        <InlineError>{formError}</InlineError>
        {field('name', 'Full name', <input id="user-name" value={form.name} onChange={set('name')} maxLength={100} className={inputClass} />, true)}
        {field('email', 'Email', <input id="user-email" type="email" value={form.email} onChange={set('email')} maxLength={254} className={inputClass} />, true)}
        <div className="grid grid-cols-2 gap-3">
          {field('role', 'System role', (
            <select id="user-role" value={form.role} onChange={set('role')} className={`${inputClass}`} data-testid="user-role-select">
              {USER_ROLE_OPTIONS.map(r => <option key={r} value={r}>{r}</option>)}
            </select>), true)}
          {field('phone', 'Contact phone', <input id="user-phone" value={form.phone} onChange={set('phone')} maxLength={30} className={inputClass} />)}
        </div>
        {field('department', 'Department', <input id="user-department" value={form.department} onChange={set('department')} maxLength={100} className={inputClass} />, editing)}
        {showLocationAssign && (
          <div className="p-3 rounded-lg border border-slate-200 bg-slate-50 space-y-2" data-testid="user-location-hubs">
            <div className="font-semibold text-slate-700">Operating cities</div>
            <p className="text-[11px] text-slate-500">
              The person sees projects, approvals, documents and alerts only for these cities. You can only assign cities you are assigned to yourself.
            </p>
            <div className="flex flex-wrap gap-3">
              {cityHubs.map(hub => (
                <label key={hub.id} className="flex items-center gap-2 text-xs font-semibold text-slate-700">
                  <input
                    type="checkbox"
                    checked={selectedHubIds.includes(hub.id)}
                    onChange={() => toggleHub(hub.id)}
                    data-testid={`user-hub-${(hub.code || '').toLowerCase()}`}
                  />
                  {hub.name}
                </label>
              ))}
              {!locationsLoaded && <span className="text-[11px] text-slate-400">Loading cities…</span>}
            </div>
          </div>
        )}
        {editing && user.role !== form.role && (
          <p className="text-slate-500">Changing the role signs the person out of every device; the new role applies when they sign in again.</p>
        )}
        {needsChoice && (
          <OpenApprovalsChoice user={user} users={users} count={needsChoice} choice={choice} setChoice={setChoice}
                               reason="Open approvals must be reassigned or left unassigned." />
        )}
        {!editing && (
          <div className="p-3 rounded-lg border border-slate-200 bg-slate-50 space-y-2">
            <label className="flex items-center gap-2 font-semibold text-slate-700">
              <input type="checkbox" checked={form.makeLogin} onChange={(e) => setForm({ ...form, makeLogin: e.target.checked })} data-testid="user-make-login" />
              Create a sign-in now
            </label>
            {form.makeLogin ? (
              <>
                {field('username', 'Username', <input id="user-username" value={form.username} onChange={set('username')} maxLength={64}
                                                       autoCapitalize="none" className={inputClass} />, true)}
                <p className="text-[11px] text-slate-500">A one-time password is generated and shown once after saving. The person must change it at first sign-in.</p>
              </>
            ) : (
              <p className="text-[11px] text-slate-500">Without a sign-in the person can be assigned approvals but cannot log in. You can create a sign-in later.</p>
            )}
          </div>
        )}
        <div className="flex items-center justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} className="px-3 py-2 rounded-lg border border-slate-300 text-slate-700 font-semibold hover:bg-slate-50">Cancel</button>
          <button type="submit" disabled={saving} data-testid="user-form-submit"
                  className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 text-white font-semibold disabled:opacity-60">
            {saving ? 'Saving...' : (editing ? 'Save changes' : 'Add user')}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

function DeactivateUserModal({ user, users, onClose, onDone, showToast }) {
  const open = user.active_assigned_count || 0;
  const [choice, setChoice] = useState({ mode: open ? 'reassign' : '', to: '' });
  const [error, setError] = useState('');
  const [saving, setSaving, savingRef] = useLoadingFlag();

  const submit = async () => {
    if (savingRef.current) return;
    let body = {};
    if (open) {
      body = choicePayload(choice);
      if (!body) { setError('Choose who takes over the open approvals, or leave them unassigned.'); return; }
    }
    setSaving(true);
    setError('');
    try {
      const res = await apiSend(`/api/users/${user.id}/deactivate`, 'POST', body);
      showToast(res.message || `${user.name} was deactivated.`);
      onDone();
    } catch (err) {
      setError(err.message);
      setSaving(false);
    }
  };

  return (
    <ModalShell title="Deactivate user" subtitle={user.name} onClose={onClose}>
      <div className="p-5 space-y-4 text-xs" data-testid="deactivate-modal">
        <InlineError>{error}</InlineError>
        <p className="text-slate-700">
          <strong>{user.name}</strong> will no longer be able to sign in and will be signed out everywhere.
          Their history stays in the system, and you can reactivate the account later.
        </p>
        {open > 0 && (
          <OpenApprovalsChoice user={user} users={users} count={open} choice={choice} setChoice={setChoice}
                               reason="Nobody can work on an approval assigned to a deactivated account." />
        )}
        <div className="flex items-center justify-end gap-2">
          <button onClick={onClose} className="px-3 py-2 rounded-lg border border-slate-300 text-slate-700 font-semibold hover:bg-slate-50">Cancel</button>
          <button onClick={submit} disabled={saving} data-testid="deactivate-confirm"
                  className="px-4 py-2 rounded-lg bg-rose-700 hover:bg-rose-800 text-white font-semibold disabled:opacity-60">
            {saving ? 'Deactivating...' : 'Deactivate'}
          </button>
        </div>
      </div>
    </ModalShell>
  );
}

function ResetPasswordModal({ user, onClose, onDone }) {
  const hasLogin = !!user.has_login;
  const [username, setUsername] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving, savingRef] = useLoadingFlag();

  const submit = async () => {
    if (savingRef.current) return;
    setSaving(true);
    setError('');
    try {
      const res = await apiSend(`/api/users/${user.id}/reset-password`, 'POST', hasLogin ? {} : { username });
      onDone({ title: hasLogin ? 'Password reset' : 'Sign-in created', subtitle: user.name,
               username: res.username, temporary_password: res.temporary_password });
    } catch (err) {
      const fe = err.body && err.body.field_errors;
      setError((fe && (fe.username || fe.password)) || err.message);
      setSaving(false);
    }
  };

  return (
    <ModalShell title={hasLogin ? 'Reset password' : 'Create sign-in'} subtitle={user.name} onClose={onClose}>
      <div className="p-5 space-y-4 text-xs" data-testid="reset-password-modal">
        <InlineError>{error}</InlineError>
        {hasLogin ? (
          <p className="text-slate-700">
            A new one-time password will be set for <strong>{user.name}</strong> ({user.username}). Their current password stops working
            and they are signed out everywhere. They must choose a new password at the next sign-in.
          </p>
        ) : (
          <div className="space-y-2">
            <p className="text-slate-700"><strong>{user.name}</strong> has no sign-in yet. Choose a username; a one-time password is generated.</p>
            <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="username" maxLength={64}
                   autoCapitalize="none" className={inputClass} data-testid="new-username" />
          </div>
        )}
        <div className="flex items-center justify-end gap-2">
          <button onClick={onClose} className="px-3 py-2 rounded-lg border border-slate-300 text-slate-700 font-semibold hover:bg-slate-50">Cancel</button>
          <button onClick={submit} disabled={saving || (!hasLogin && !username.trim())} data-testid="reset-confirm"
                  className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 text-white font-semibold disabled:opacity-60">
            {saving ? 'Working...' : (hasLogin ? 'Reset password' : 'Create sign-in')}
          </button>
        </div>
      </div>
    </ModalShell>
  );
}

function RolesPanel() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let ignore = false;
    apiGet('/api/roles').then(d => { if (!ignore) setData(d); }).catch(err => { if (!ignore) setError(err.message); });
    return () => { ignore = true; };
  }, []);
  if (error) return <div className="p-6 text-center text-xs text-rose-700" role="alert">Could not load roles: {error}</div>;
  if (!data) return <div className="p-6 text-center text-xs text-slate-500">Loading roles...</div>;

  const roleNames = data.roles.map(r => r.name);
  const groups = [];
  data.permissions.forEach(row => {
    let g = groups.find(x => x.name === row.group);
    if (!g) { g = { name: row.group, rows: [] }; groups.push(g); }
    g.rows.push(row);
  });
  return (
    <div className="space-y-5" data-testid="roles-panel">
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        {data.roles.map(r => (
          <div key={r.name} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="flex items-center justify-between mb-1">
              <span className="text-sm font-bold text-slate-900">{r.name}</span>
              <span className="text-[11px] font-mono text-slate-500">{r.active_users} active</span>
            </div>
            <p className="text-[11px] text-slate-600 leading-snug">{r.description}</p>
          </div>
        ))}
      </div>
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="cscd-table text-left text-xs">
          <thead>
            <tr className={tableHeaderClass}>
              <th className={tableThClass}>What the role can do</th>
              {roleNames.map(r => <th key={r} className={`${tableThClass} text-center`}>{r}</th>)}
            </tr>
          </thead>
          <tbody className={tableBodyClass}>
            {groups.map(g => (
              <React.Fragment key={g.name}>
                <tr className="bg-slate-100"><td colSpan={roleNames.length + 1} className="py-2 px-3 text-[11px] font-bold uppercase tracking-wide text-slate-700">{g.name}</td></tr>
                {g.rows.map(row => (
                  <tr key={row.capability} className={`${tableRowClass} border-t border-slate-100`} data-testid="permission-row">
                    <td className="py-3 px-3">
                      <div className="font-semibold text-slate-900">{row.capability}</div>
                      {row.note && <div className="text-[11px] font-medium text-slate-600">{row.note}</div>}
                    </td>
                    {roleNames.map(r => (
                      <td key={r} className="py-2.5 px-3 text-center">
                        {row.roles[r]
                          ? <span className="text-emerald-600 font-bold" title="Allowed" aria-label="Allowed">&#10003;</span>
                          : <span className="text-slate-300" title="Not allowed" aria-label="Not allowed">&mdash;</span>}
                      </td>
                    ))}
                  </tr>
                ))}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-[11px] text-slate-500">
        This table is generated from the rules the server enforces, so it always matches what each role can really do.
      </p>
    </div>
  );
}

function UserStatusBadges({ u, isManager }) {
  if (!u.active) return <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-slate-200 text-slate-600" data-testid="status-inactive">Inactive</span>;
  return (
    <div className="flex flex-col items-center gap-1">
      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800" data-testid="status-active">Active</span>
      {isManager && u.locked && <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-100 text-rose-800" data-testid="status-locked">Locked</span>}
      {isManager && u.must_change_password && <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800">Must change password</span>}
    </div>
  );
}

function UserAdminActions({ u, currentUser, onEdit, onDeactivate, onActivate, onReset, onUnlock }) {
  const self = u.id === currentUser.id;
  const link = 'text-[11px] font-semibold hover:underline';
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1" data-testid={`user-actions-${u.id}`}>
      <button onClick={() => onEdit(u)} className={`${link} text-brand-700`} data-testid="user-edit">Edit</button>
      {!!u.active && !self && <button onClick={() => onReset(u)} className={`${link} text-brand-700`} data-testid="user-reset">{u.has_login ? 'Reset password' : 'Create sign-in'}</button>}
      {!!u.active && !!u.locked && <button onClick={() => onUnlock(u)} className={`${link} text-amber-700`} data-testid="user-unlock">Unlock</button>}
      {!!u.active && !self && <button onClick={() => onDeactivate(u)} className={`${link} text-rose-700`} data-testid="user-deactivate">Deactivate</button>}
      {!u.active && <button onClick={() => onActivate(u)} className={`${link} text-emerald-700`} data-testid="user-activate">Reactivate</button>}
    </div>
  );
}

function UserDirectory({ users, currentUser, onRefresh, showToast }) {
  const manager = isManagerUser(currentUser);
  const [form, setForm] = useState(null);                 // { user } for edit, {} for add
  const [deactivating, setDeactivating] = useState(null);
  const [resetting, setResetting] = useState(null);
  const [secret, setSecret] = useState(null);
  const [showInactive, setShowInactive] = useState(true);

  const run = async (fn, failure) => {
    try { const res = await fn(); showToast((res && res.message) || 'Done.'); onRefresh(); } catch (err) { showToast(err.message || failure, 'error'); }
  };
  const visible = users.filter(u => showInactive || u.active);

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      <div className="p-4 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h3 className="font-bold text-slate-900 text-sm">Legal Department Personnel</h3>
          <p className="text-[11px] text-slate-500">
            Add people, change roles, deactivate accounts and reset passwords. Everything is recorded in the audit history.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-1.5 text-[11px] text-slate-600">
            <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} data-testid="show-inactive" /> Show inactive
          </label>
          {manager && (
            <button onClick={() => setForm({})} data-testid="add-user"
                    className="flex items-center gap-1.5 px-3 py-1.5 bg-brand-600 hover:bg-brand-700 text-white rounded-lg text-xs font-semibold shadow-sm">
              <Icon name="plus" className="w-3.5 h-3.5" /><span>Add user</span>
            </button>
          )}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="cscd-table text-left text-xs">
          <thead>
            <tr className={tableHeaderClass}>
              <th className={tableThClass}>Name</th>
              <th className={tableThClass}>Role</th>
              <th className={tableThClass}>Email</th>
              <th className={`${tableThClass} text-center`}>Status</th>
              {manager && <th className={tableThClass}>Actions</th>}
            </tr>
          </thead>
          <tbody className={tableBodyClass}>
            {visible.map(u => (
              <tr key={u.id} className={`${tableRowClass} ${u.active ? '' : 'opacity-70'}`} data-testid="user-row" data-user-id={u.id}>
                <td className="py-3 px-3">
                  <div className="flex items-center gap-2">
                    <div className="w-7 h-7 rounded-full bg-brand-600 text-white font-bold flex items-center justify-center text-[10px] shrink-0">{u.avatar}</div>
                    <div className="min-w-0">
                      <div className={`${recordTitleClass} truncate`}>{u.name}{u.id === currentUser.id && <span className="ml-1.5 text-[10px] font-semibold text-brand-700">(you)</span>}</div>
                    </div>
                  </div>
                </td>
                <td className="py-3 px-3">
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                    u.role === 'Legal Manager' ? 'bg-brand-100 text-brand-700' :
                    u.role === 'Legal Executive' ? 'bg-blue-100 text-blue-800' : 'bg-slate-100 text-slate-700'
                  }`}>{u.role}</span>
                </td>
                <td className={`py-3 px-3 ${recordDateMutedClass}`}>{u.email}</td>
                <td className="py-2.5 px-3 text-center"><UserStatusBadges u={u} isManager={manager} /></td>
                {manager && (
                  <td className="py-2.5 px-3">
                    <UserAdminActions u={u} currentUser={currentUser}
                      onEdit={(x) => setForm({ user: x })}
                      onDeactivate={setDeactivating}
                      onActivate={(x) => run(() => apiSend(`/api/users/${x.id}/activate`, 'POST', {}), 'Could not reactivate the user')}
                      onReset={setResetting}
                      onUnlock={(x) => run(() => apiSend(`/api/users/${x.id}/unlock`, 'POST', {}), 'Could not unlock the account')} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {form && (
        <UserFormModal user={form.user} users={users} showToast={showToast} onClose={() => setForm(null)}
                       onSaved={(created) => { setForm(null); onRefresh(); if (created) setSecret(created); }} />
      )}
      {deactivating && (
        <DeactivateUserModal user={deactivating} users={users} showToast={showToast} onClose={() => setDeactivating(null)}
                             onDone={() => { setDeactivating(null); onRefresh(); }} />
      )}
      {resetting && (
        <ResetPasswordModal user={resetting} onClose={() => setResetting(null)}
                            onDone={(result) => { setResetting(null); onRefresh(); setSecret(result); }} />
      )}
      {secret && <TemporaryPasswordModal result={secret} onClose={() => setSecret(null)} />}
    </div>
  );
}

// ---- Dashboard insights -------------------------------------------------------------------
function InsightBar({ label, value, max, color, testId }) {
  const pct = max > 0 ? Math.round((value / max) * 100) : 0;
  return (
    <div className="space-y-1" data-testid={testId}>
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-medium text-slate-700">{label}</span>
        <span className="font-mono font-bold text-slate-700">{value}</span>
      </div>
      <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }}></div>
      </div>
    </div>
  );
}

function DashboardInsights({ stats, currentUser, onOpenTab }) {
  if (!stats || !stats.deadline_buckets) return null;
  const mine = stats.my_work || {};
  const pr = stats.priority_distribution || {};
  const db = stats.deadline_buckets;
  const wa = stats.waiting_at_authority || {};
  const trend = stats.monthly_trend || [];
  const workload = stats.workload || [];
  const isExec = currentUser && currentUser.role === 'Legal Executive';
  const prMax = Math.max(1, ...Object.values(pr));
  const dbMax = Math.max(1, ...Object.values(db));
  const waMax = Math.max(1, ...Object.values(wa));
  const trendMax = Math.max(1, ...trend.map(t => Math.max(t.registered, t.approved)));
  const wlMax = Math.max(1, ...workload.map(w => w.open_count));
  const showMine = isExec;
  const showWorkload = !isExec && workload.length > 0;

  return (
    <section className="space-y-2" data-testid="dashboard-insights" data-scope={stats.insights_scope || 'organisation'}>
      <div className="flex items-baseline justify-between gap-2">
        <div>
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">3. Snapshot</h2>
          <p className="text-[12px] text-slate-500">How open work is spread — not a second dashboard.</p>
        </div>
        {isExec && (
          <button
            onClick={() => onOpenTab && onOpenTab('my-approvals')}
            className="text-[11px] font-semibold text-slate-700 hover:text-slate-900 shrink-0"
          >
            Open my approvals
          </button>
        )}
      </div>

      {showMine && mine.my_pending_expedites > 0 && (
        <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2" data-testid="my-work">
          {mine.my_pending_expedites} expedite request{mine.my_pending_expedites === 1 ? '' : 's'} waiting for a decision.
        </p>
      )}
      {showMine && !(mine.my_pending_expedites > 0) && <div className="hidden" data-testid="my-work" />}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-2" data-testid="deadline-outlook">
          <h3 className={sectionTitleClass}>Deadlines</h3>
          <InsightBar label="Overdue" value={db.overdue} max={dbMax} color="bg-rose-500" testId="bucket-overdue" />
          <InsightBar label="Within 7 days" value={db.within_7} max={dbMax} color="bg-orange-500" testId="bucket-within_7" />
          <InsightBar label="8–30 days" value={(db.within_15 || 0) + (db.within_30 || 0)} max={dbMax} color="bg-blue-400" testId="bucket-within_15" />
          <div className="hidden"><InsightBar label="16 to 30 days" value={db.within_30} max={dbMax} color="bg-blue-400" testId="bucket-within_30" /></div>
          <InsightBar label="Later" value={db.later} max={dbMax} color="bg-slate-400" testId="bucket-later" />
          {db.no_date > 0 && <InsightBar label="No date" value={db.no_date} max={dbMax} color="bg-slate-300" testId="bucket-no_date" />}
        </div>

        <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-2" data-testid="waiting-at-authority">
          <h3 className={sectionTitleClass}>With the authority</h3>
          <InsightBar label="Up to 15 days" value={wa.d0_15 || 0} max={waMax} color="bg-emerald-400" />
          <InsightBar label="16 to 30 days" value={wa.d16_30 || 0} max={waMax} color="bg-amber-400" />
          <InsightBar label="Over 30 days" value={(wa.d31_60 || 0) + (wa.d60_plus || 0)} max={waMax} color="bg-rose-500" />
        </div>

        <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-2" data-testid="priority-mix">
          <h3 className={sectionTitleClass}>Priority</h3>
          <InsightBar label="Critical" value={pr.Critical || 0} max={prMax} color="bg-rose-500" />
          <InsightBar label="High" value={pr.High || 0} max={prMax} color="bg-orange-500" />
          <InsightBar label="Medium / Low" value={(pr.Medium || 0) + (pr.Low || 0)} max={prMax} color="bg-slate-400" />
        </div>
      </div>

      <div className={`grid grid-cols-1 ${showWorkload ? 'lg:grid-cols-2' : ''} gap-3`}>
        {showWorkload && (
          <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-2" data-testid="workload">
            <h3 className={sectionTitleClass}>Workload</h3>
            {workload.map(w => (
              <div key={w.id} className="space-y-1" data-testid="workload-row">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-medium text-slate-700 truncate">{w.name}</span>
                  <span className="font-mono font-bold text-slate-700 whitespace-nowrap">
                    {w.open_count}
                    {w.overdue_count > 0 && <span className="ml-1.5 text-rose-600">{w.overdue_count} overdue</span>}
                  </span>
                </div>
                <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
                  <div className="h-full rounded-full bg-slate-700" style={{ width: `${Math.round((w.open_count / wlMax) * 100)}%` }}></div>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="bg-white p-4 rounded-xl border border-slate-200" data-testid="monthly-trend">
          <div className="flex items-center justify-between mb-2">
            <h3 className={sectionTitleClass}>Last six months</h3>
            <p className="text-[11px] text-slate-500 flex items-center gap-2">
              <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-slate-700"></span>Registered</span>
              <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-emerald-500"></span>Approved</span>
            </p>
          </div>
          <div className="flex items-end justify-between gap-2 h-20">
            {trend.map(t => (
              <div key={t.month} className="flex-1 flex flex-col items-center gap-1 h-full justify-end" data-testid="trend-month">
                <div className="flex items-end gap-0.5 h-14 w-full justify-center">
                  <div className="w-2 bg-slate-700 rounded-t" style={{ height: `${Math.round((t.registered / trendMax) * 100)}%`, minHeight: t.registered ? '2px' : 0 }} title={`Registered: ${t.registered}`}></div>
                  <div className="w-2 bg-emerald-500 rounded-t" style={{ height: `${Math.round((t.approved / trendMax) * 100)}%`, minHeight: t.approved ? '2px' : 0 }} title={`Approved: ${t.approved}`}></div>
                </div>
                <span className="text-[10px] text-slate-500">{MONTHS[parseInt(t.month.slice(5, 7), 10) - 1]}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

// ---- Report tables ------------------------------------------------------------------------------
function ReportTable({ columns, rows, empty = 'No records match the selected filters.' }) {
  if (!rows || rows.length === 0) return <div className="p-6 text-center text-xs text-slate-500" data-testid="report-empty">{empty}</div>;
  return (
    <table className="cscd-table text-left text-xs" data-testid="report-table">
      <thead>
        <tr className={tableHeaderClass}>
          {columns.map(c => <th key={c.label} className={`${tableThClass} ${c.center ? 'text-center' : ''}`}>{c.label}</th>)}
        </tr>
      </thead>
      <tbody className={tableBodyClass}>
        {rows.map((r, i) => (
          <tr key={r.id || i} className={tableRowClass} data-testid="report-row">
            {columns.map(c => (
              <td key={c.label} className={`py-3 px-3 ${c.center ? 'text-center' : ''} ${c.cls || 'text-slate-800 font-medium'}`}>
                {c.render ? c.render(r) : (r[c.key] ?? '-')}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const REPORT_STATUS_OPTIONS = APPROVAL_STATUSES;
const REPORT_PRIORITY_OPTIONS = ['Critical', 'High', 'Medium', 'Low'];

const REPORT_TABLES = {
  pending_overdue: { key: 'pending_overdue_report', columns: [
    { label: 'Approval', key: 'approval_type', cls: 'font-bold text-slate-950' },
    { label: 'Project', key: 'project_name', cls: 'font-semibold text-slate-800' },
    { label: 'Authority', key: 'authority_name', cls: 'font-semibold text-slate-800' },
    { label: 'Status', render: r => <StatusBadge status={r.current_status} /> },
    { label: 'Priority', render: r => <PriorityBadge priority={r.priority} /> },
    { label: 'Deadline', render: r => <span className={recordDateClass}>{formatDay(r.official_deadline) || '—'}</span> },
    { label: 'Deadline status', render: r => <span className={r.deadline_status === 'Overdue' ? 'font-bold text-rose-700' : 'font-semibold text-emerald-700'}>{r.deadline_status}</span> },
    { label: 'Assigned to', render: r => r.assigned_to_name || 'Unassigned', cls: 'font-semibold text-slate-800' }] },
  upcoming_renewals: { key: 'renewals_report', columns: [
    { label: 'Approval', key: 'approval_type', cls: 'font-bold text-slate-950' },
    { label: 'Project', key: 'project_name', cls: 'font-semibold text-slate-800' },
    { label: 'Authority', key: 'authority_name', cls: 'font-semibold text-slate-800' },
    { label: 'Status', render: r => <StatusBadge status={r.current_status} /> },
    { label: 'Valid until', render: r => <span className={recordDateClass}>{formatDay(r.validity_expiry_date) || '—'}</span> },
    { label: 'Renewal due', render: r => <span className={recordDateClass}>{formatDay(r.renewal_due_date) || '—'}</span> },
    { label: 'Assigned to', render: r => r.assigned_to_name || 'Unassigned', cls: 'font-semibold text-slate-800' }] },
  priority_escalation: { key: 'priority_report', columns: [
    { label: 'Approval', key: 'approval_type', cls: 'font-bold text-slate-950' },
    { label: 'Project', key: 'project_name', cls: 'font-semibold text-slate-800' },
    { label: 'Status', render: r => <StatusBadge status={r.current_status} /> },
    { label: 'Chosen', key: 'base_priority', cls: 'font-semibold' },
    { label: 'Effective', render: r => <PriorityBadge priority={r.priority} auto={r.escalated} reason={r.priority_reason || ''} expedited={!!r.expedited} /> },
    { label: 'Why', render: r => r.priority_reason || (r.expedited ? 'Expedited' : '—'), cls: 'text-slate-700 font-medium' },
    { label: 'Deadline', render: r => <span className={recordDateClass}>{formatDay(r.official_deadline) || '—'}</span> },
    { label: 'Days left', center: true, render: r => r.days_to_deadline === null || r.days_to_deadline === undefined ? '—' :
        <span className={r.days_to_deadline < 0 ? 'font-bold text-rose-700' : 'font-bold text-slate-900'}>{r.days_to_deadline}</span> },
    { label: 'Assigned to', render: r => r.assigned_to_name || 'Unassigned', cls: 'font-semibold text-slate-800' }] },
  expedite_requests: { key: 'expedite_report', columns: [
    { label: 'Approval', key: 'approval_type', cls: 'font-bold text-slate-950' },
    { label: 'Project', key: 'project_name', cls: 'font-semibold text-slate-800' },
    { label: 'Status', render: r => <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${EXPEDITE_STATUS_STYLE[r.status] || ''}`}>{r.status}</span> },
    { label: 'Requested by', render: r => `${r.requested_by_name} (${r.requested_by_role})`, cls: 'font-semibold text-slate-800' },
    { label: 'Requested', render: r => <span className={recordDateClass}>{formatStamp(r.requested_at)}</span> },
    { label: 'Reason', key: 'reason', cls: 'text-slate-700 font-medium' },
    { label: 'Decided by', render: r => r.decided_by_name || '—', cls: 'font-semibold text-slate-800' },
    { label: 'Days to decide', center: true, render: r => r.days_to_decide ?? '—' },
    { label: 'Expedite ended', render: r => r.ended_at ? <span className={recordDateClass}>{formatDay(r.ended_at)}</span> : '—' }] },
  renewal_cycles: { key: 'renewal_cycles_report', columns: [
    { label: 'Approval', key: 'approval_type', cls: 'font-bold text-slate-950' },
    { label: 'Project', key: 'project_name', cls: 'font-semibold text-slate-800' },
    { label: 'Authority', key: 'authority_name', cls: 'font-semibold text-slate-800' },
    { label: 'Cycle', key: 'cycle_number', center: true, cls: 'font-bold' },
    { label: 'Status', render: r => <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${RENEWAL_STATUS_STYLE[r.status] || ''}`}>{r.status}</span> },
    { label: 'Previous expiry', render: r => <span className={recordDateClass}>{formatDay(r.previous_validity_expiry_date) || '—'}</span> },
    { label: 'New expiry', render: r => <span className={recordDateClass}>{formatDay(r.new_validity_expiry_date) || '—'}</span> }] }
};

// ============================================================================
// AI ASSISTANT — lively, scannable cards + grounded ask
// ============================================================================
const CHAT_STARTERS = [
  { label: 'What’s overdue?', q: 'What are the approvals that are overdue?' },
  { label: 'My open work', q: 'What are my open approvals?' },
  { label: 'How do I submit?', q: 'How do I change status and submit an approval?' },
];

function enrichChatText(text, onOpenCode) {
  const nodes = [];
  const src = String(text || '');
  // Bold spans, approval codes, or in-app screen hashes (#/deadlines).
  const re = /(\*\*[^*]+\*\*|LGL-\d{4}-\d+|`#\/[a-z0-9\-_/]+`|#\/[a-z0-9\-_/]+)/gi;
  const codeRe = /LGL-\d{4}-\d+/i;
  const hashRe = /^`?(#\/[a-z0-9\-_/]+)`?$/i;
  let last = 0;
  let m;
  let key = 0;
  const goHash = (hash) => {
    const next = hash.startsWith('#') ? hash : `#${hash}`;
    try {
      history.replaceState(null, '', `${window.location.pathname}${window.location.search}${next}`);
      window.dispatchEvent(new Event('hashchange'));
    } catch (_) {
      window.location.hash = next;
    }
  };
  const codeButton = (code, k) => (
    onOpenCode ? (
      <button
        key={`c${k}`}
        type="button"
        onClick={() => onOpenCode(code.toUpperCase())}
        className="inline font-mono font-bold text-sky-700 hover:text-sky-900 underline underline-offset-2 decoration-sky-300"
        title={`Open ${code.toUpperCase()}`}
      >
        {code.toUpperCase()}
      </button>
    ) : (
      <span key={`c${k}`} className="font-mono font-bold text-sky-800">{code.toUpperCase()}</span>
    )
  );
  const hashButton = (hash, k) => (
    <button
      key={`h${k}`}
      type="button"
      onClick={() => goHash(hash)}
      className="inline font-mono text-[11px] font-semibold text-sky-700 hover:text-sky-900 underline underline-offset-2 decoration-sky-300"
      title={`Go to ${hash}`}
    >
      {hash}
    </button>
  );
  while ((m = re.exec(src)) !== null) {
    if (m.index > last) nodes.push(src.slice(last, m.index));
    const token = m[0];
    if (token.startsWith('**')) {
      const inner = token.slice(2, -2);
      const codeHit = codeRe.exec(inner);
      if (codeHit && inner.trim().toUpperCase() === codeHit[0].toUpperCase()) {
        nodes.push(codeButton(codeHit[0], key++));
      } else if (codeHit) {
        // Bold text that includes a code — keep emphasis, make the code openable.
        const before = inner.slice(0, codeHit.index);
        const after = inner.slice(codeHit.index + codeHit[0].length);
        nodes.push(
          <strong key={`b${key++}`} className="font-semibold text-slate-900">
            {before}
            {codeButton(codeHit[0], key++)}
            {after}
          </strong>
        );
      } else {
        nodes.push(<strong key={`b${key++}`} className="font-bold text-slate-900">{inner}</strong>);
      }
    } else if (hashRe.test(token)) {
      const hash = token.replace(/^`|`$/g, '');
      nodes.push(hashButton(hash, key++));
    } else {
      nodes.push(codeButton(token, key++));
    }
    last = m.index + token.length;
  }
  if (last < src.length) nodes.push(src.slice(last));
  return nodes;
}

const isTableLine = (line) => /^\s*\|.*\|\s*$/.test(line);
const tableCells = (line) => line.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());

function ChatTable({ lines, onOpenCode }) {
  const rows = lines.filter(l => !/^\s*\|?\s*:?-{2,}/.test(l)).map(tableCells);
  const [head, ...body] = rows;
  if (!head) return null;
  return (
    <div className="my-1.5 overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full text-[12px] leading-snug">
        <thead className="bg-slate-50">
          <tr>{head.map((h, i) => <th key={i} className="px-2.5 py-1.5 text-left font-bold text-slate-700 whitespace-nowrap">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {body.map((r, i) => (
            <tr key={i}>{head.map((_, j) => <td key={j} className="px-2.5 py-1.5 text-slate-700 align-top">{enrichChatText(r[j] || '', onOpenCode)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function formatAssistantText(text, onOpenCode) {
  const lines = String(text || '').split('\n');
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    if (isTableLine(lines[i])) {
      const start = i;
      while (i + 1 < lines.length && isTableLine(lines[i + 1])) i++;
      out.push(<ChatTable key={`t${start}`} lines={lines.slice(start, i + 1)} onOpenCode={onOpenCode} />);
      continue;
    }
    const heading = lines[i].match(/^\s*#{1,4}\s+(.*)$/);
    if (heading) {
      out.push(
        <div key={i} className="text-[13.5px] font-bold text-slate-900 leading-snug mt-1 first:mt-0 mb-1">
          {enrichChatText(heading[1], onOpenCode)}
        </div>
      );
      continue;
    }
    out.push(formatAssistantLine(lines[i], i, onOpenCode));
  }
  return out;
}

function formatAssistantLine(line, i, onOpenCode) {
  const stepMatch = line.match(/^\s*(\d+)\.\s+(.*)$/);
  const bullet = /^\s*[-•*]\s+/.test(line);
  if (stepMatch) {
    return (
      <div key={i} className="chat-step">
        <span className="chat-step-num">{stepMatch[1]}</span>
        <span className="min-w-0 text-[13px] text-slate-700 leading-snug">
          {enrichChatText(stepMatch[2], onOpenCode)}
        </span>
      </div>
    );
  }
  const body = bullet ? line.replace(/^\s*[-•*]\s+/, '') : line;
  const content = enrichChatText(body, onOpenCode);
  if (bullet) {
    return (
      <div key={i} className="flex gap-2.5 my-0.5">
        <span className="chat-bullet select-none">•</span>
        <span className="min-w-0 text-[13px] text-slate-700 leading-snug">{content}</span>
      </div>
    );
  }
  if (!line.trim()) return <div key={i} className="h-2" />;
  // Lead line (often bold count / headline) reads a bit larger.
  const isLead = i === 0 || /^\*\*/.test(line.trim());
  return (
    <div
      key={i}
      className={isLead
        ? 'text-[13.5px] font-medium text-slate-800 leading-snug'
        : 'text-[13px] text-slate-700 leading-snug'}
    >
      {content}
    </div>
  );
}

function chatDateTone(iso) {
  if (!iso) return 'text-slate-500';
  if (iso < appToday) return 'text-rose-700 font-semibold';
  const soon = new Date(appToday + 'T00:00:00');
  soon.setDate(soon.getDate() + 15);
  const cutoff = soon.toLocaleDateString('en-CA');
  if (iso <= cutoff) return 'text-amber-800 font-semibold';
  return 'text-slate-600';
}

function ChatApprovalCard({ card, onOpen }) {
  if (!card) return null;
  const due = card.renewal_due || card.deadline || card.validity;
  const dueLabel = card.renewal_due ? 'Renewal due' : (card.deadline ? 'Deadline' : (card.validity ? 'Valid until' : null));
  const tone =
    card.status === 'Expired' || (due && due < appToday) ? 'border-rose-200 hover:border-rose-300'
      : card.status === 'Approved' ? 'border-emerald-200 hover:border-emerald-300'
        : 'border-slate-200 hover:border-sky-300';
  return (
    <button
      type="button"
      onClick={() => card.id && onOpen && onOpen(card.id)}
      className={`w-full text-left rounded-xl border bg-white hover:shadow-md px-3 py-2.5 transition group ${tone}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="font-mono text-[11px] font-bold text-sky-700 group-hover:text-sky-900">{card.code}</div>
        <div className="shrink-0 flex flex-col items-end gap-0.5">
          {card.status && <StatusBadge status={card.status} />}
          {card.priority && (
            <span className={`text-[10px] font-bold ${
              card.priority === 'Critical' ? 'text-rose-700' :
              card.priority === 'High' ? 'text-orange-700' : 'text-slate-500'
            }`}>{card.priority}</span>
          )}
        </div>
      </div>
      <div className="text-[13px] font-bold text-slate-900 leading-snug mt-1.5 line-clamp-2">{card.type}</div>
      {card.project && <div className="text-[11px] text-slate-500 truncate mt-0.5">{card.project}</div>}
      {card.authority && <div className="text-[10px] text-slate-400 truncate">{card.authority}</div>}
      {(card.assignee || (card.assignees && card.assignees.length > 0)) && (
        <div className="text-[11px] text-slate-700 mt-1 truncate">
          <span className="text-slate-400 font-medium">Assignee · </span>
          {(card.assignees && card.assignees.length ? card.assignees : [card.assignee]).filter(Boolean).join(', ')}
        </div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
        {dueLabel && due && (
          <span className={chatDateTone(due)}>{dueLabel} {displayDate(due)}</span>
        )}
        {card.preparation_should_begin && (
          <span className="text-amber-800 font-semibold">Prep renewal</span>
        )}
        <span className="ml-auto text-[10px] font-semibold text-sky-600 group-hover:underline">
          Open record →
        </span>
      </div>
    </button>
  );
}

/** Compact roster rows: "Approval name - Project" + smaller executive, chevron to open. */
function ChatApprovalListRow({ card, onOpen }) {
  if (!card) return null;
  const title = card.type || card.code || 'Approval';
  const project = card.project || '';
  const exec = (card.assignees && card.assignees.length
    ? card.assignees
    : (card.assignee ? [card.assignee] : [])
  ).filter(Boolean).join(', ');
  const statusTone =
    card.status === 'Expired' || card.status === 'Rejected' ? 'bg-rose-100 text-rose-800'
      : card.status === 'Approved' ? 'bg-emerald-100 text-emerald-800'
        : 'bg-sky-100 text-sky-800';
  return (
    <button
      type="button"
      onClick={() => card.id && onOpen && onOpen(card.id)}
      className="w-full flex items-start gap-2.5 px-3 py-2.5 text-left hover:bg-sky-50 transition border-b border-slate-100/80 last:border-b-0 group"
      title={card.code ? `Open ${card.code}` : 'Open record'}
    >
      <span className="mt-1.5 w-2 h-2 rounded-full bg-sky-500 ring-2 ring-sky-100 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <div className="text-[13px] font-semibold text-slate-900 leading-snug">
          {title}
          {project ? (
            <span className="font-medium text-slate-500"> — {project}</span>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 mt-1">
          {card.status && (
            <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-md ${statusTone}`}>{card.status}</span>
          )}
          {card.code && (
            <span className="font-mono text-[10px] font-semibold text-sky-700">{card.code}</span>
          )}
        </div>
        {exec ? (
          <div className="text-[11px] text-slate-500 mt-0.5 truncate">{exec}</div>
        ) : null}
      </div>
      <Icon
        name="chevronRight"
        className="w-4 h-4 text-slate-300 group-hover:text-sky-600 shrink-0 mt-1 transition"
      />
    </button>
  );
}

/** Brief stays in the bubble; list + chevron to open each record. */
function ChatRecordsDropdown({ cards, onOpen }) {
  const [expanded, setExpanded] = useState(false);
  if (!cards || cards.length === 0) return null;
  const n = cards.length;
  return (
    <div className="rounded-xl border border-sky-100 bg-white overflow-hidden shadow-sm" data-testid="chat-records-list">
      <button
        type="button"
        onClick={() => setExpanded(v => !v)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2 text-left bg-sky-50/70 hover:bg-sky-50 transition"
        aria-expanded={expanded}
        data-testid="chat-records-toggle"
      >
        <div className="text-[11px] font-bold uppercase tracking-wide text-sky-800">
          {expanded ? `Records · ${n}` : `Show records · ${n}`}
        </div>
        <Icon
          name="chevronDown"
          className={`w-4 h-4 text-sky-600 shrink-0 transition-transform ${expanded ? 'rotate-180' : ''}`}
        />
      </button>
      {expanded && (
        <div className="border-t border-sky-100">
          {cards.map(card => (
            <ChatApprovalListRow key={card.id || card.code} card={card} onOpen={onOpen} />
          ))}
        </div>
      )}
    </div>
  );
}

function ChatAssistant({ currentUser, onOpenApproval, resumeKey = 0 }) {
  const firstName = currentUser && currentUser.name ? currentUser.name.split(' ')[0] : '';
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [online, setOnline] = useState(true);
  const [showChips, setShowChips] = useState(true);
  const listRef = useRef(null);
  const inputRef = useRef(null);
  const lastResumeKeyRef = useRef(resumeKey);
  const [messages, setMessages] = useState([{
    role: 'assistant',
    text: firstName ? `Hi **${firstName}**. Ask about your records or how to use the app.` : 'Hi. Ask about your records or how to use the app.',
    welcome: true,
  }]);

  const focusInput = () => {
    const el = inputRef.current;
    if (!el || el.disabled) return;
    try {
      el.focus({ preventScroll: true });
    } catch (_) {
      el.focus();
    }
  };

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [messages, open, busy]);

  // Re-open after the user closes an approval that was opened from this chat.
  useEffect(() => {
    if (!resumeKey || resumeKey === lastResumeKeyRef.current) return;
    lastResumeKeyRef.current = resumeKey;
    setOpen(true);
  }, [resumeKey]);

  // When the panel opens (or finishes answering), keep the composer focused.
  useEffect(() => {
    if (!open || busy) return undefined;
    const t = window.setTimeout(focusInput, 30);
    return () => window.clearTimeout(t);
  }, [open, busy]);

  // While open, typed characters go to the chat box even if focus drifted away.
  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (e) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target;
      const tag = (target && target.tagName) ? target.tagName.toLowerCase() : '';
      const inEditable = tag === 'input' || tag === 'textarea' || tag === 'select'
        || (target && target.isContentEditable);
      if (inEditable && target !== inputRef.current) return;
      if (target === inputRef.current) return;
      if (e.key === 'Escape') {
        setOpen(false);
        return;
      }
      if (e.key === 'Enter') {
        e.preventDefault();
        focusInput();
        return;
      }
      if (e.key.length !== 1) return;
      e.preventDefault();
      focusInput();
      setInput(prev => `${prev}${e.key}`);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  const openById = (id) => {
    if (onOpenApproval) onOpenApproval(id);
    setOpen(false);
  };

  const openByCode = async (code) => {
    const normalized = String(code || '').toUpperCase().trim();
    if (!normalized) return;
    // Prefer a card from this chat (has the approval id already).
    const hit = [...messages].reverse().flatMap(m => m.cards || []).find(
      c => (c.code || '').toUpperCase() === normalized
    );
    if (hit && hit.id) {
      openById(hit.id);
      return;
    }
    // Resolve from the live chatbot API when the answer was text-only.
    try {
      const data = await apiGet(`/api/chatbot/approvals?search=${encodeURIComponent(normalized)}&limit=5`);
      const rows = (data && data.approvals) || [];
      const match = rows.find(r => (r.approval_code || '').toUpperCase() === normalized) || rows[0];
      if (match && match.id) {
        openById(match.id);
        return;
      }
    } catch (err) {
      console.error(err);
    }
    setMessages(m => [...m, {
      role: 'assistant',
      text: `I couldn’t open **${normalized}** — it may be outside your visible records.`,
      error: true,
    }]);
  };

  const ask = async (question) => {
    const q = (question || '').trim();
    if (!q || busy) return;
    setShowChips(false);
    setInput('');
    const history = messages
      .filter(m => m && (m.role === 'user' || m.role === 'assistant') && m.text && !m.welcome && !m.error)
      .slice(-10)
      .map(m => ({ role: m.role, text: String(m.text).slice(0, 2000) }));
    setMessages(m => [...m, { role: 'user', text: q }, {
      role: 'assistant',
      text: '',
      streaming: true,
      cards: [],
    }]);
    setBusy(true);
    const patchLast = (updater) => {
      setMessages(m => {
        const next = m.slice();
        const i = next.length - 1;
        if (i < 0 || next[i].role !== 'assistant') return m;
        next[i] = updater(next[i]);
        return next;
      });
    };
    try {
      const res = await fetch('/api/chatbot/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: q, history, stream: true }),
      });
      if (!res.ok) {
        let errText = `Request failed (HTTP ${res.status})`;
        try {
          const body = await res.json();
          if (body && body.error) errText = body.error;
        } catch (_) { /* ignore */ }
        setOnline(false);
        patchLast(() => ({
          role: 'assistant',
          text: errText || 'I couldn’t get an answer right now. Try again in a moment.',
          error: true,
        }));
        return;
      }
      if (!res.body || !res.body.getReader) {
        // Fallback if streaming body is unavailable.
        const data = await res.json();
        const cards = data.cards || [];
        const answer = (data.answer || data.headline || '').trim();
        setOnline(true);
        patchLast(() => ({
          role: 'assistant',
          text: answer || (cards.length ? 'Matching records below.' : 'No answer was returned.'),
          cards,
          meta: data.evidence_summary,
          cardList: cards.length > 0,
        }));
        return;
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let assembled = '';
      setOnline(true);
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          let ev;
          try { ev = JSON.parse(trimmed); } catch (_) { continue; }
          if (ev.type === 'token' && typeof ev.text === 'string') {
            assembled += ev.text;
            const snapshot = assembled;
            patchLast(msg => ({ ...msg, text: snapshot, streaming: true }));
          } else if (ev.type === 'done') {
            const cards = ev.cards || [];
            const answer = (ev.answer || ev.headline || assembled || '').trim();
            patchLast(() => ({
              role: 'assistant',
              text: answer || (cards.length ? 'Matching records below.' : 'No answer was returned.'),
              headline: null,
              cards,
              meta: ev.evidence_summary,
              cardList: cards.length > 0,
              streaming: false,
            }));
          } else if (ev.type === 'error') {
            setOnline(false);
            patchLast(() => ({
              role: 'assistant',
              text: ev.error || 'I couldn’t get an answer right now. Try again in a moment.',
              error: true,
            }));
          }
        }
      }
      // If the stream ended without a done event, keep whatever we assembled.
      patchLast(msg => (
        msg.streaming
          ? {
              ...msg,
              text: (assembled || msg.text || '').trim() || 'No answer was returned.',
              streaming: false,
            }
          : msg
      ));
    } catch (err) {
      console.error(err);
      setOnline(false);
      patchLast(() => ({
        role: 'assistant',
        text: 'I lost the connection for a second. Check the network and ask again.',
        error: true,
      }));
    } finally {
      setBusy(false);
    }
  };

  const submitAsk = (e) => {
    if (e) e.preventDefault();
    ask(input);
  };

  return (
    <>
      {open && (
        <div
          className="chat-panel fixed bottom-24 right-5 z-[60] w-[min(100vw-1.5rem,26rem)] h-[min(80vh,38rem)] flex flex-col rounded-2xl overflow-hidden"
          role="dialog"
          aria-label="AI Assistant"
          data-testid="chat-assistant-panel"
          onMouseDown={(e) => {
            // Keep typing focus on the composer unless the user clicked another control.
            const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
            if (tag !== 'button' && tag !== 'a' && tag !== 'input') {
              requestAnimationFrame(focusInput);
            }
          }}
        >
          <div className="chat-panel-header flex items-center justify-between px-4 py-3.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="inline-flex w-8 h-8 rounded-full bg-white/20 text-white items-center justify-center ring-1 ring-white/30">
                <Icon name="messageCircle" className="w-4 h-4" />
              </span>
              <div className="min-w-0">
                <div className="text-[15px] font-bold leading-tight tracking-tight">Legal Assistant</div>
                <div className="flex items-center gap-1.5 mt-0.5 text-[11px] text-sky-100 font-medium">
                  <span className={`inline-block w-1.5 h-1.5 rounded-full ${online ? 'bg-emerald-300' : 'bg-amber-300'}`} />
                  {online ? 'Ready' : 'Limited connection'}
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="p-1.5 rounded-lg text-white/80 hover:text-white hover:bg-white/15"
              aria-label="Close assistant"
            >
              <Icon name="x" className="w-4 h-4" />
            </button>
          </div>

          <div ref={listRef} className="chat-panel-body flex-1 overflow-y-auto px-3.5 py-3.5 space-y-3">
            {messages.map((msg, idx) => (
              <div key={idx} className={msg.role === 'user' ? 'flex justify-end' : ''}>
                {msg.role === 'user' ? (
                  <div className="chat-bubble-user max-w-[88%] rounded-2xl rounded-br-md text-white px-3.5 py-2.5 text-[13px] leading-snug">
                    {msg.text}
                  </div>
                ) : (
                  <div className="max-w-full space-y-2">
                    <div className={`rounded-2xl rounded-bl-md px-3.5 py-3 ${
                      msg.error
                        ? 'bg-rose-50 border border-rose-200 text-rose-900'
                        : msg.welcome
                          ? 'chat-bubble-bot text-slate-600'
                          : 'chat-bubble-bot'
                    }`}>
                      {msg.streaming && !msg.text ? (
                        <span className="inline-flex items-center gap-1.5 text-[12px] text-sky-700 font-semibold">
                          <span className="inline-flex gap-0.5">
                            <span className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-bounce" style={{ animationDelay: '0ms' }} />
                            <span className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-bounce" style={{ animationDelay: '120ms' }} />
                            <span className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-bounce" style={{ animationDelay: '240ms' }} />
                          </span>
                          Writing…
                        </span>
                      ) : (
                        <>
                          {formatAssistantText(msg.text, openByCode)}
                          {msg.streaming && (
                            <span className="inline-block w-1.5 h-3 ml-0.5 align-middle bg-sky-500 animate-pulse rounded-sm" aria-hidden="true" />
                          )}
                        </>
                      )}
                    </div>
                    {msg.cards && msg.cards.length > 0 && (
                      <ChatRecordsDropdown cards={msg.cards} onOpen={openById} />
                    )}
                    {msg.welcome && showChips && (
                      <div className="flex flex-wrap gap-1.5 pt-0.5">
                        {CHAT_STARTERS.map(chip => (
                          <button
                            key={chip.label}
                            type="button"
                            disabled={busy}
                            onClick={() => ask(chip.q)}
                            className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-white border border-sky-200 text-sky-800 hover:bg-sky-50 hover:border-sky-400 shadow-sm disabled:opacity-50 transition"
                          >
                            {chip.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>

          <form
            className="p-3 border-t border-slate-200 bg-white"
            onSubmit={submitAsk}
            data-testid="chat-assistant-form"
          >
            <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 pl-3.5 pr-1.5 py-1 focus-within:border-sky-400 focus-within:ring-2 focus-within:ring-sky-100 focus-within:bg-white transition">
              <input
                ref={inputRef}
                type="text"
                name="chat-question"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  // Enter sends (Shift+Enter ignored — single-line field).
                  if (e.key === 'Enter' || e.keyCode === 13) {
                    e.preventDefault();
                    e.stopPropagation();
                    if (!busy && input.trim()) submitAsk(e);
                  }
                }}
                placeholder="Ask about records or how-to…"
                disabled={busy}
                autoComplete="off"
                autoFocus
                enterKeyHint="send"
                className="flex-1 min-w-0 bg-transparent text-[13px] text-slate-800 placeholder:text-slate-400 outline-none py-1.5"
                data-testid="chat-assistant-input"
              />
              <button
                type="submit"
                disabled={busy || !input.trim()}
                className="shrink-0 w-9 h-9 rounded-full bg-sky-500 hover:bg-sky-600 disabled:opacity-40 text-white flex items-center justify-center shadow-md shadow-sky-500/30 transition"
                aria-label="Send"
                data-testid="chat-assistant-send"
              >
                <Icon name="sendUp" className="w-4 h-4" />
              </button>
            </div>
          </form>
        </div>
      )}

      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className={`chat-launcher fixed bottom-5 right-5 z-[60] w-14 h-14 rounded-full text-white flex items-center justify-center ${open ? 'open' : ''}`}
        aria-label={open ? 'Close AI Assistant' : 'Open AI Assistant'}
        data-testid="chat-assistant-launcher"
      >
        <Icon name={open ? 'x' : 'messageCircle'} className="w-6 h-6" />
      </button>
    </>
  );
}

// ============================================================================
// MOUNT APPLICATION
// ============================================================================
const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(<Root />);
