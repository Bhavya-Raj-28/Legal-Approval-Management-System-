"""
Read-only chatbot data API: authentication, assignee and location isolation.

Uses the same temporary database pattern as verify_auth / verify_workflow. Never opens the
original OneDrive legal_approvals.db. CSCD_DISABLE_EMAIL is inherited from verify_system.

Run:  python verify_chatbot.py
"""
import _bootstrap  # noqa: F401
import unittest

import verify_system as vs
from verify_auth import AuthTestCase, EXEC_ID, _db

from auth import hash_password
from assignees import ensure_assignee_schema, set_assignees
from locations import ensure_location_schema, set_user_locations

# Second Legal Executive in sample data (assignee on approval 2 in seed).
OTHER_EXEC_ID = 4
OTHER_EXEC_USER = 'legal_exec_b'
OTHER_EXEC_PASS = 'test-exec-B-Pass-004'


class ChatbotCase(AuthTestCase):
    """Fresh seeded DB per test, then Hyd/Warangal fixtures for isolation checks."""

    def setUp(self):
        super().setUp()
        conn = _db()
        try:
            ensure_location_schema(conn)
            ensure_assignee_schema(conn)

            conn.execute(
                "INSERT INTO locations (code, name, active, city_group, is_hub) "
                "VALUES ('WARANGAL', 'Warangal, Telangana', 1, 'WARANGAL', 0)")
            war = conn.execute("SELECT id FROM locations WHERE code = 'WARANGAL'").fetchone()['id']
            hyd = conn.execute(
                "SELECT id FROM locations WHERE city_group = 'HYDERABAD' AND COALESCE(is_hub, 0) = 0 "
                "ORDER BY id LIMIT 1"
            ).fetchone()
            if hyd is None:
                hyd = conn.execute("SELECT id FROM locations WHERE code = 'HYDERABAD'").fetchone()
            self.hyd_id = hyd['id']
            self.war_id = war

            # Project 1 → Hyderabad; project 2 → Warangal.
            conn.execute(
                "UPDATE projects SET location = 'Hyderabad', location_id = ? WHERE id = 1",
                (self.hyd_id,))
            conn.execute(
                "UPDATE projects SET location = 'Warangal, Telangana', location_id = ? WHERE id = 2",
                (self.war_id,))

            # Login for the second executive.
            conn.execute(
                "UPDATE users SET username = ?, password_hash = ?, role = 'Legal Executive', "
                "active = 1, must_change_password = 0, email_verified = 1, onboarding_completed = 1 "
                "WHERE id = ?",
                (OTHER_EXEC_USER, hash_password(OTHER_EXEC_PASS), OTHER_EXEC_ID),
            )

            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            set_user_locations(conn, OTHER_EXEC_ID, [self.war_id])
            # Managers are location-scoped too: this one covers both hubs plus Warangal.
            hubs = [r['id'] for r in conn.execute(
                "SELECT id FROM locations WHERE COALESCE(is_hub, 0) = 1").fetchall()]
            manager_id = conn.execute(
                "SELECT id FROM users WHERE username = 'legal_manager'").fetchone()['id']
            set_user_locations(conn, manager_id, [*hubs, self.war_id])

            # Approval 7: assigned to Hyd exec, Hyd project — visible only to that exec (+ managers).
            conn.execute(
                "UPDATE approvals SET project_id = 1, assigned_to_id = ?, assigned_to_name = 'Kiran', "
                "current_status = 'Approved', renewal_required = 1 WHERE id = 7",
                (EXEC_ID,))
            set_assignees(conn, 7, [EXEC_ID], assigned_by_name='Test')

            # Approval 8: assigned to Warangal exec, Warangal project.
            conn.execute(
                "UPDATE approvals SET project_id = 2, assigned_to_id = ?, assigned_to_name = 'Other', "
                "current_status = 'Submitted' WHERE id = 8",
                (OTHER_EXEC_ID,))
            set_assignees(conn, 8, [OTHER_EXEC_ID], assigned_by_name='Test')

            # Approval 4: assigned to Hyd exec but moved to Warangal project → location blocks Hyd exec.
            conn.execute(
                "UPDATE approvals SET project_id = 2, assigned_to_id = ?, assigned_to_name = 'Kiran', "
                "current_status = 'Under Review' WHERE id = 4",
                (EXEC_ID,))
            # A stale cross-location assignment (set_assignees now refuses to create one).
            conn.execute("DELETE FROM approval_assignees WHERE approval_id = 4")
            conn.execute("INSERT INTO approval_assignees (approval_id, user_id) VALUES (4, ?)", (EXEC_ID,))

            conn.commit()
        finally:
            conn.close()

        self.manager = self.as_user('legal_manager')
        self.exec_hyd = self.as_user('legal_exec')
        # Login second executive with the password we just set.
        client = vs.app.test_client()
        res = client.post('/api/auth/login', json={
            'username': OTHER_EXEC_USER, 'password': OTHER_EXEC_PASS})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        client.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
        self.exec_war = client

    def ids(self, client):
        res = client.get('/api/chatbot/approvals')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return {row['id'] for row in res.json['approvals']}


class TestChatbotAuthAndSurface(ChatbotCase):
    def test_01_anonymous_is_refused(self):
        anon = self.anonymous()
        for path in ('/api/chatbot/approvals', '/api/chatbot/approvals/7', '/api/chatbot/context'):
            self.assertEqual(anon.get(path).status_code, 401, path)

    def test_02_mutating_methods_are_not_allowed(self):
        for method in ('post', 'put', 'patch', 'delete'):
            res = getattr(self.exec_hyd, method)('/api/chatbot/approvals')
            self.assertIn(res.status_code, (403, 405), method)

    def test_03_payload_is_read_only_and_whitelisted(self):
        res = self.exec_hyd.get('/api/chatbot/approvals/7')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        body = res.json
        self.assertTrue(body.get('read_only'))
        self.assertEqual(body['approval_code'], 'LGL-2026-007')
        self.assertNotIn('password_hash', body)
        self.assertNotIn('file_path', body)
        self.assertIn('renewals', body)

        ctx = self.exec_hyd.get('/api/chatbot/context')
        self.assertEqual(ctx.status_code, 200)
        self.assertTrue(ctx.json['read_only'])
        self.assertEqual(ctx.json['scope'], 'location')
        self.assertEqual(ctx.json['user']['role'], 'Legal Executive')


class TestChatbotIsolation(ChatbotCase):
    def test_01_cross_location_isolation(self):
        """Executives see approvals in their locations only (not cross-location)."""
        hyd_ids = self.ids(self.exec_hyd)
        war_ids = self.ids(self.exec_war)
        self.assertIn(7, hyd_ids)
        self.assertNotIn(8, hyd_ids)
        self.assertIn(8, war_ids)
        self.assertNotIn(7, war_ids)

        self.assertIn(self.exec_hyd.get('/api/chatbot/approvals/8').status_code, (403, 404))
        self.assertIn(self.exec_war.get('/api/chatbot/approvals/7').status_code, (403, 404))

        # Approval 4 is assigned to Hyd exec but lives on Warangal project 2 —
        # Hyd location scope still excludes it; Warangal location includes it.
        self.assertNotIn(4, hyd_ids)
        self.assertIn(self.exec_hyd.get('/api/chatbot/approvals/4').status_code, (403, 404))
        self.assertIn(4, war_ids)
        self.assertEqual(self.exec_war.get('/api/chatbot/approvals/4').status_code, 200)

    def test_02_unassigned_in_location_is_visible(self):
        """Unassigned approvals in an executive's location appear (matches project screen)."""
        self.execute(
            "UPDATE approvals SET project_id = 1, assigned_to_id = NULL, "
            "current_status = 'Expired' WHERE id = 18"
        )
        conn = _db()
        try:
            conn.execute("DELETE FROM approval_assignees WHERE approval_id = 18")
            conn.execute("UPDATE projects SET location_id = ? WHERE id = 1", (self.hyd_id,))
            conn.commit()
        finally:
            conn.close()
        hyd_ids = self.ids(self.exec_hyd)
        self.assertIn(18, hyd_ids)
        self.assertEqual(self.exec_hyd.get('/api/chatbot/approvals/18').status_code, 200)

    def test_03_manager_sees_authorised_org_data(self):
        mgr_ids = self.ids(self.manager)
        self.assertIn(7, mgr_ids)
        self.assertIn(8, mgr_ids)
        self.assertIn(4, mgr_ids)
        for aid in (4, 7, 8):
            self.assertEqual(self.manager.get(f'/api/chatbot/approvals/{aid}').status_code, 200)
        ctx = self.manager.get('/api/chatbot/context')
        self.assertEqual(ctx.status_code, 200)
        self.assertEqual(ctx.json['scope'], 'organisation')

    def test_04_search_and_status_stay_inside_scope(self):
        # Search must not leak Warangal approval 8 to the Hyd executive.
        res = self.exec_hyd.get('/api/chatbot/approvals?search=LGL-2026-008')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json['approvals'], [])
        res = self.exec_war.get('/api/chatbot/approvals?status=Submitted')
        self.assertEqual(res.status_code, 200)
        ids = {r['id'] for r in res.json['approvals']}
        self.assertIn(8, ids)
        self.assertNotIn(7, ids)


class TestChatbotAsk(ChatbotCase):
    """Grounded ask endpoint: retrieval stays scoped; model is mocked (no live vLLM)."""

    def test_01_ask_requires_auth_and_question(self):
        self.assertEqual(self.anonymous().post('/api/chatbot/ask', json={'question': 'Hi'}).status_code, 401)
        res = self.exec_hyd.post('/api/chatbot/ask', json={})
        self.assertEqual(res.status_code, 400)

    def test_02_ask_grounds_on_scoped_evidence_only(self):
        from unittest.mock import patch
        import chatbot_rag

        captured = {}

        def fake_chat(messages):
            captured['messages'] = messages
            # Prove evidence for Hyd approval 7 is present and Warangal 8 is absent for Hyd exec.
            blob = messages[-1]['content']
            self.assertIn('LGL-2026-007', blob)
            self.assertNotIn('LGL-2026-008', blob)
            return 'Approval LGL-2026-007 is in your visible records.'

        with patch.object(chatbot_rag, 'get_chat_provider') as mock_provider:
            mock_provider.return_value.chat.side_effect = (
                lambda messages, max_tokens=None: fake_chat(messages)
            )
            mock_provider.return_value.config.max_tokens = 20000
            res = self.exec_hyd.post('/api/chatbot/ask', json={
                'question': 'What is the status of LGL-2026-007?'
            })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertTrue(res.json['read_only'])
        self.assertEqual(res.json['scope'], 'location')
        self.assertIn('LGL-2026-007', res.json['answer'])
        self.assertIn('LGL-2026-007', res.json.get('cited_approval_codes') or [])

    def test_03_ask_does_not_leak_cross_location_to_model(self):
        from unittest.mock import patch
        import json
        import chatbot_rag

        seen = {}

        def fake_chat(messages):
            blob = messages[-1]['content']
            marker = 'EVIDENCE (JSON — answer only from this):\n'
            self.assertIn(marker, blob)
            evidence = json.loads(blob.split(marker, 1)[1])
            codes = {a.get('code') for a in evidence.get('approvals') or []}
            seen['codes'] = codes
            # Out-of-scope ids must not appear in the evidence pack (question text may name them).
            self.assertNotIn('LGL-2026-008', codes)
            self.assertNotIn('LGL-2026-004', codes)
            self.assertIn('LGL-2026-007', codes)
            return 'Only in-scope approvals were provided.'

        with patch.object(chatbot_rag, 'get_chat_provider') as mock_provider:
            mock_provider.return_value.chat.side_effect = (
                lambda messages, max_tokens=None: fake_chat(messages)
            )
            mock_provider.return_value.config.max_tokens = 20000
            res = self.exec_hyd.post('/api/chatbot/ask', json={
                'question': 'List every approval including LGL-2026-008 and LGL-2026-004'
            })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        # Warangal-location approvals must not appear in Hyd executive evidence.
        self.assertNotIn('LGL-2026-008', seen.get('codes') or set())
        self.assertNotIn('LGL-2026-004', seen.get('codes') or set())

    def test_04_model_unreachable_returns_503(self):
        from unittest.mock import patch
        import chatbot_rag
        from ai_provider import AIProviderConnectionError

        # Must be an open-ended ask that hits the model (not a deterministic count/list).
        with patch.object(chatbot_rag, 'get_chat_provider') as mock_provider:
            mock_provider.return_value.chat.side_effect = AIProviderConnectionError('refused')
            mock_provider.return_value.chat_stream.side_effect = AIProviderConnectionError('refused')
            mock_provider.return_value.config.max_tokens = 20000
            res = self.manager.post('/api/chatbot/ask', json={
                'question': 'Explain the recent history and status of LGL-2026-007 in a short narrative',
            })
        self.assertEqual(res.status_code, 503)
        self.assertIn('unreachable', res.json['error'].lower())

    def test_04b_stream_emits_ndjson_tokens(self):
        """stream=true returns NDJSON meta/token/done for deterministic answers."""
        res = self.manager.post(
            '/api/chatbot/ask',
            json={'question': 'who are the legal executives', 'stream': True},
        )
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertIn('ndjson', (res.content_type or '').lower())
        lines = [ln for ln in res.get_data(as_text=True).splitlines() if ln.strip()]
        events = [__import__('json').loads(ln) for ln in lines]
        types = [e.get('type') for e in events]
        self.assertIn('meta', types)
        self.assertIn('token', types)
        self.assertIn('done', types)
        done = next(e for e in events if e.get('type') == 'done')
        self.assertIn('Kiran', done.get('answer') or '')
        self.assertEqual(done.get('cards') or [], [])

    def test_05_expired_question_returns_only_expired_cards(self):
        """Status questions must not mix Approved (or other) cards into the response."""
        # Fixture: 7 is Approved; Expired 18 is unassigned but in Hyd location (like Ankura).
        self.execute(
            "UPDATE approvals SET current_status = 'Expired', project_id = 1, "
            "assigned_to_id = NULL, renewal_required = 1 WHERE id = 18"
        )
        from locations import set_user_locations
        conn = _db()
        try:
            conn.execute("DELETE FROM approval_assignees WHERE approval_id = 18")
            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            conn.execute("UPDATE projects SET location_id = ? WHERE id = 1", (self.hyd_id,))
            conn.execute(
                "UPDATE approvals SET current_status = 'Approved', project_id = 1 WHERE id = 7")
            conn.commit()
        finally:
            conn.close()

        # The answer itself lists the records (heading + table); no duplicate cards underneath.
        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'what are the expired approvals overall'
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertEqual(res.json.get('cards') or [], [])
        self.assertIn('Expired', res.json.get('answer') or '')
        self.assertNotIn('LGL-2026-007', res.json.get('answer') or '')
        self.assertEqual(res.json.get('scope'), 'location')
        self.assertNotIn('- **LGL-', res.json.get('answer') or '')
        self.assertEqual(res.json.get('headline'), res.json.get('answer'))

        # Listing names only Expired approvals (no Approved mix-in), with the status in the heading.
        res_list = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'list the expired approvals'
        })
        self.assertEqual(res_list.status_code, 200, res_list.get_data(as_text=True))
        listed = res_list.json.get('answer') or ''
        codes = set(res_list.json.get('cited_approval_codes') or [])
        self.assertTrue(listed.startswith('### Expired approvals'), listed)
        self.assertIn('LGL-2026-018', codes)
        self.assertNotIn('LGL-2026-007', codes)
        self.assertNotIn('Status', listed.splitlines()[1] if '\n' in listed else '', 'status is not repeated per row')

    def test_06_renewal_question_is_card_summary_not_duplicate_prose(self):
        self.execute(
            "UPDATE approvals SET current_status = 'Expired', project_id = 1, "
            "renewal_required = 1, renewal_due_date = '2026-09-15', assigned_to_id = NULL WHERE id = 18"
        )
        conn = _db()
        try:
            conn.execute("DELETE FROM approval_assignees WHERE approval_id = 18")
            conn.execute("UPDATE projects SET location_id = ? WHERE id = 1", (self.hyd_id,))
            conn.commit()
        finally:
            conn.close()

        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'what are the projects that need renewal'
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertEqual(res.json.get('cards') or [], [])
        answer = res.json.get('answer') or ''
        self.assertEqual(answer, res.json.get('headline'))
        self.assertRegex(answer, r'^### Renewals due \(\d+\)')
        self.assertIn('LGL-2026-018', answer)
        # Rejected approvals and renewals years away are not "due".
        for row in answer.splitlines():
            self.assertNotIn('| Rejected |', row)
        self.assertNotIn('Renewal due 2028', answer)
        self.assertEqual(answer.count('LGL-2026-018'), 1, 'no record is repeated')

        res_list = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'list the renewals that need attention'
        })
        self.assertEqual(res_list.status_code, 200, res_list.get_data(as_text=True))
        self.assertIn('LGL-2026-018', res_list.json.get('cited_approval_codes') or [])

    def test_07_project_b_does_not_match_bhooja_and_lists_assignees(self):
        """'project b' must resolve to Project B, not My Home Bhooja; who-questions name executives."""
        from assignees import set_assignees
        from locations import set_user_locations
        from auth import hash_password

        conn = _db()
        try:
            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            # Ensure a Bhooja-like project exists in the same location (false-friend for letter "b").
            conn.execute(
                "UPDATE projects SET name = 'My Home Bhooja', location_id = ? WHERE id = 1",
                (self.hyd_id,),
            )
            conn.execute(
                "UPDATE projects SET name = 'Project B', location_id = ? WHERE id = 2",
                (self.hyd_id,),
            )
            # Approval 7 on Bhooja (should NOT appear for "project b").
            conn.execute(
                "UPDATE approvals SET project_id = 1, current_status = 'Approved', "
                "assigned_to_id = ? WHERE id = 7",
                (EXEC_ID,),
            )
            set_assignees(conn, 7, [EXEC_ID], assigned_by_name='Test')
            # Approval 8 on Project B assigned to Hyd exec (Warangal fixture moved to Hyd).
            conn.execute(
                "UPDATE approvals SET project_id = 2, current_status = 'Submitted', "
                "assigned_to_id = ? WHERE id = 8",
                (EXEC_ID,),
            )
            set_assignees(conn, 8, [EXEC_ID], assigned_by_name='Test')
            # Second executive also on Project B.
            conn.execute(
                "UPDATE users SET username = ?, password_hash = ?, role = 'Legal Executive', "
                "active = 1, must_change_password = 0, email_verified = 1, onboarding_completed = 1, "
                "name = 'Co Exec' WHERE id = ?",
                (OTHER_EXEC_USER, hash_password(OTHER_EXEC_PASS), OTHER_EXEC_ID),
            )
            set_user_locations(conn, OTHER_EXEC_ID, [self.hyd_id])
            set_assignees(conn, 8, [EXEC_ID, OTHER_EXEC_ID], assigned_by_name='Test')
            conn.commit()
        finally:
            conn.close()

        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'who are the legal executives taking care of project b approvals'
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        cards = res.json.get('cards') or []
        # People answer: names only, no approval-card dump / code list.
        self.assertEqual(cards, [])
        self.assertIn('Project B', answer)
        self.assertNotIn('Bhooja', answer)
        self.assertNotIn('LGL-2026-', answer)
        self.assertTrue('Kiran' in answer or 'Co Exec' in answer, answer)

    def test_07b_questions_about_one_approval_get_its_status_owner_and_documents(self):
        """'status of irrigation approval in project B' answers that approval, not a count."""
        conn = _db()
        try:
            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            conn.execute("UPDATE projects SET name = 'Project B', location_id = ? WHERE id = 2", (self.hyd_id,))
            conn.execute("UPDATE projects SET name = 'My Home Avatar', location_id = ? WHERE id = 1", (self.hyd_id,))
            irrigation = conn.execute("SELECT id FROM authorities WHERE code = 'IRRIGATION'").fetchone()['id']
            fire = conn.execute("SELECT id FROM authorities WHERE code = 'FIRE'").fetchone()['id']
            # Every other approval on Project B is something else.
            conn.execute("UPDATE approvals SET authority_id = ?, approval_type = 'Fire NOC' WHERE project_id = 2",
                         (fire,))
            conn.execute(
                "UPDATE approvals SET project_id = 2, authority_id = ?, approval_type = 'Irrigation Approval', "
                "authority_name = 'Govt of Telangana Irrigation & CAD Department', "
                "current_status = 'Under Review', submission_date = '2026-11-02', assigned_to_id = ? WHERE id = 8",
                (irrigation, EXEC_ID))
            set_assignees(conn, 8, [EXEC_ID], assigned_by_name='Test')
            conn.execute(
                "INSERT INTO documents (document_code, title, category, document_type, project_id, approval_id, "
                "file_path, file_size, version, uploaded_by, verification_status) VALUES ('DOC-2026-901', "
                "'Irrigation NOC application', 'Supporting Documents', 'PDF', 2, 8, 'missing.pdf', '1 KB', 'v1.0', "
                "'Tester', 'Pending')")
            conn.commit()
            code = conn.execute("SELECT approval_code FROM approvals WHERE id = 8").fetchone()['approval_code']
            exec_name = conn.execute("SELECT name FROM users WHERE id = ?", (EXEC_ID,)).fetchone()['name']
        finally:
            conn.close()

        def ask(question):
            res = self.manager.post('/api/chatbot/ask', json={'question': question})
            self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
            return res.json

        status = ask('whats the status of irrigation approval in project B')
        # Heading with the approval, then project and status pointers — nothing that was not asked.
        self.assertEqual(status['answer'].splitlines(), [
            f'### Irrigation Approval ({code})',
            '- **Project:** Project B',
            '- **Status:** **Under Review** (submitted 02 Nov 2026)',
        ])
        self.assertEqual(status['cited_approval_codes'], [code])

        who = ask('who is dealing with the irrigation approval in project B')
        self.assertIn(f'- **Assigned to:** {exec_name}', who['answer'])
        self.assertNotIn('Under Review', who['answer'])

        docs = ask('show me the documents for irrigation approval in project B')
        self.assertIn('DOC-2026-901', docs['answer'])
        # Document answers always state the delay and the assigned employee.
        self.assertIn('- **Delay:** None', docs['answer'])
        self.assertIn(f'- **Assigned to:** {exec_name}', docs['answer'])

        by_code = ask(f'what is the status of {code}')
        self.assertIn('Under Review', by_code['answer'])

        missing = ask('what is the status of the RERA approval in project B')
        self.assertIn("couldn't find", missing['answer'])
        self.assertIn('Irrigation Approval', missing['answer'])

    def test_07c_typo_and_shared_words_still_pick_the_named_project(self):
        """'prject my home avatar' → only My Home Avatar, never My Home Bhooja; one short line."""
        conn = _db()
        try:
            for pid, name in ((1, 'My Home Avatar'), (3, 'My Home Bhooja')):
                conn.execute("UPDATE projects SET name = ?, location_id = ? WHERE id = ?", (name, self.hyd_id, pid))
            conn.execute(
                "UPDATE approvals SET project_id = 1, approval_type = 'NOC Height Clearance', "
                "current_status = 'Approved', validity_expiry_date = '2027-03-31' WHERE id = 7")
            conn.execute(
                "UPDATE approvals SET project_id = 3, approval_type = 'NOC Height Clearance', "
                "current_status = 'Under Review' WHERE id = 9")
            conn.commit()
            avatar_code = conn.execute("SELECT approval_code FROM approvals WHERE id = 7").fetchone()[0]
            bhooja_code = conn.execute("SELECT approval_code FROM approvals WHERE id = 9").fetchone()[0]
        finally:
            conn.close()

        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'what is the status of the noc height clearance of prject my home avatar'})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json['answer']
        self.assertIn(avatar_code, answer)
        self.assertIn('Approved', answer)
        self.assertIn('31 Mar 2027', answer)
        self.assertNotIn(bhooja_code, answer)
        self.assertNotIn('Bhooja', answer)
        cited = res.json['cited_approval_codes']
        self.assertIn(avatar_code, cited)
        self.assertNotIn(bhooja_code, cited)
        # The seed has two height clearances on Avatar: a heading plus one compact table row each.
        self.assertEqual(len(answer.strip().splitlines()), len(cited) + 3, answer)
        self.assertTrue(all(len(line) < 160 for line in answer.splitlines()), answer)

        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'status of noc height clearance for avatar'})
        self.assertEqual(set(res.json['cited_approval_codes']), set(cited))

    def test_08_executive_roster_is_names_only(self):
        import chatbot_rag
        self.assertTrue(chatbot_rag._question_wants_executive_roster('who are the legal executives'))
        self.assertTrue(chatbot_rag._question_wants_executive_roster('list the legal executives'))
        self.assertTrue(chatbot_rag._question_wants_executive_roster(
            chatbot_rag.normalize_casual_question('lis tout he legal executives')))
        self.assertFalse(chatbot_rag._question_wants_executive_roster(
            'list legal executives based on their distribution of work'))
        self.assertTrue(chatbot_rag._question_wants_workload(
            'list out the legal executives based on their distribution of work'))

        for question in (
            'who are the legal executives',
            'list the legal executives',
            'lis tout he legal executives',
        ):
            res = self.manager.post('/api/chatbot/ask', json={'question': question})
            self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
            answer = res.json.get('answer') or ''
            self.assertEqual(res.json.get('cards') or [], [], question)
            self.assertIn('Legal Executive', answer, question)
            self.assertNotIn('LGL-2026-', answer, question)
            self.assertNotIn("Here's the quick look", answer, question)
            self.assertIn('Kiran', answer, question)

        # Workload / distribution → people + open counts, still no approval cards.
        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'list out the legal executives based on their distribution of work',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertEqual(res.json.get('cards') or [], [])
        self.assertIn('workload', answer.lower())
        self.assertIn('Kiran', answer)
        self.assertNotIn('LGL-2026-', answer)
        self.assertNotIn("Here's the quick look", answer)
        self.assertRegex(answer, r'\*\*\d+\*\* open')

    def test_08b_help_answers_are_grounded_and_role_aware(self):
        """How-to questions use real screens/roles — never invent Manager-only steps for executives."""
        import chatbot_help

        self.assertTrue(chatbot_help.help_should_handle('How do I assign an approval?'))
        self.assertTrue(chatbot_help.help_should_handle('where do i find deadlines'))
        self.assertTrue(chatbot_help.help_should_handle('why cant i submit'))
        self.assertTrue(chatbot_help.help_should_handle('guide me on deadlines'))
        self.assertFalse(chatbot_help.help_should_handle('list pending approvals'))
        self.assertFalse(chatbot_help.help_should_handle('what is the status of LGL-2026-007'))
        self.assertFalse(chatbot_help.help_should_handle('what are the approvals that are overdue'))
        self.assertFalse(chatbot_help.help_should_handle('overdue approvals'))
        self.assertFalse(chatbot_help.help_should_handle('what is the progress on Project B'))
        self.assertFalse(chatbot_help.help_should_handle('deadlines'))  # bare topic ≠ guide

        # Manager: assign help mentions Assign / All Approvals.
        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'How do I assign an approval to an executive?',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertEqual(res.json.get('cards') or [], [])
        self.assertIn('#/all-approvals', answer)
        self.assertRegex(answer, r'Assign|Reassign')
        self.assertNotIn('LGL-2026-', answer)

        # Executive: assign help must say Manager-only — no fake Assign button.
        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'How do I assign an approval?',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = (res.json.get('answer') or '').lower()
        self.assertIn('legal manager', answer)
        self.assertIn('#/my-approvals', res.json.get('answer') or '')

        # Submit / status gates stay grounded in workflow.py (Review Approved + documents).
        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'why cant i submit an approval',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertIn('Review Approved', answer)
        self.assertIn('document', answer.lower())

        # Create project — managers get New Project → Register Project click path.
        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'how do i create new project',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertIn('New Project', answer)
        self.assertIn('Register Project', answer)
        self.assertIn('#/projects', answer)
        self.assertNotIn('New Project Profile', answer)

        # Executives are told New Project is manager-only (button is not shown for them).
        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'how do i create new project',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertIn('Legal Manager', answer)
        self.assertIn('New Project', answer)

        # Live record ask must still return cards / counts — not the help corpus.
        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'list pending approvals',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertNotIn('If a button isn’t showing', res.json.get('answer') or '')

        # Overdue / progress asks are live data — never the Deadlines how-to guide.
        res = self.manager.post('/api/chatbot/ask', json={
            'question': 'what are the approvals that are overdue',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertNotIn('quick guide', answer.lower())
        self.assertNotIn('Record verified date', answer)
        self.assertTrue(answer.startswith('### Overdue approvals') or answer.startswith('No overdue approvals'), answer)

    def test_09_pending_and_yet_to_be_approved_mean_open_not_approved(self):
        """Alternate phrasings for open work must not be read as status=Approved."""
        import chatbot_rag
        self.assertIsNone(chatbot_rag.detect_status_filter('yet to be approved'))
        self.assertTrue(chatbot_rag.detect_open_filter('what are the pending approvals'))
        self.assertTrue(chatbot_rag.detect_open_filter(
            'what are the approvals that are yet to be approved'))
        self.assertEqual(chatbot_rag.detect_status_filter('approved approvals'), 'Approved')

        # One open approval in Hyd scope; keep 7 Approved as a trap.
        self.execute(
            "UPDATE approvals SET current_status = 'Under Review', project_id = 1, "
            "assigned_to_id = ? WHERE id = 8",
            (EXEC_ID,),
        )
        from assignees import set_assignees
        from locations import set_user_locations
        conn = _db()
        try:
            set_assignees(conn, 8, [EXEC_ID], assigned_by_name='Test')
            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            conn.execute("UPDATE projects SET location_id = ? WHERE id = 1", (self.hyd_id,))
            conn.execute(
                "UPDATE approvals SET project_id = 1, current_status = 'Approved' WHERE id = 7")
            conn.commit()
        finally:
            conn.close()

        for question in (
            'what are the pending approvals',
            'what are the approvals that are yet to be approved',
            'show open approvals',
        ):
            res = self.exec_hyd.post('/api/chatbot/ask', json={'question': question})
            self.assertEqual(res.status_code, 200, question)
            answer = (res.json.get('answer') or '').lower()
            self.assertNotIn('approved approval', answer, question)
            self.assertTrue('open' in answer or '1' in answer, answer)

        # Follow-up "yesz" after a pending ask must list open cards (not Approved).
        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'yesz',
            'history': [
                {'role': 'user', 'text': 'what are the pending approvals'},
                {'role': 'assistant', 'text': 'I found 1 open approval. Ask me to list them.'},
            ],
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        codes = set(res.json.get('cited_approval_codes') or [])
        self.assertTrue(answer.startswith('### Open approvals'), answer)
        self.assertIn('LGL-2026-008', codes)
        self.assertNotIn('LGL-2026-007', codes)
        self.assertNotIn('Approved', answer)

    def test_10a_my_attention_is_assignee_scoped_for_executive(self):
        """Legal Executive 'need my attention' must not list other executives' work."""
        import chatbot_rag
        self.assertTrue(chatbot_rag._question_wants_mine(
            'what approvals need my attention right now'))

        # Approval 7 → Hyd exec (self); approval 8 moved to Hyd but assigned to other exec.
        from assignees import set_assignees
        from locations import set_user_locations
        conn = _db()
        try:
            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            set_user_locations(conn, OTHER_EXEC_ID, [self.hyd_id])
            conn.execute("UPDATE projects SET location_id = ? WHERE id = 1", (self.hyd_id,))
            conn.execute(
                "UPDATE approvals SET project_id = 1, current_status = 'Under Review', "
                "official_deadline = '2026-11-20', assigned_to_id = ? WHERE id = 7",
                (EXEC_ID,),
            )
            set_assignees(conn, 7, [EXEC_ID], assigned_by_name='Test')
            conn.execute(
                "UPDATE approvals SET project_id = 1, current_status = 'Submitted', "
                "official_deadline = '2026-11-19', assigned_to_id = ? WHERE id = 8",
                (OTHER_EXEC_ID,),
            )
            set_assignees(conn, 8, [OTHER_EXEC_ID], assigned_by_name='Test')
            conn.commit()
        finally:
            conn.close()

        res = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'what approvals need my attention right now',
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = (res.json.get('answer') or '').lower()
        self.assertIn('assigned to you', answer)

        res_list = self.exec_hyd.post('/api/chatbot/ask', json={
            'question': 'yes',
            'history': [
                {'role': 'user', 'text': 'what approvals need my attention right now'},
                {'role': 'assistant', 'text': res.json.get('answer') or ''},
            ],
        })
        self.assertEqual(res_list.status_code, 200, res_list.get_data(as_text=True))
        codes = set(res_list.json.get('cited_approval_codes') or [])
        self.assertIn('LGL-2026-007', codes)
        self.assertNotIn('LGL-2026-008', codes)
        # Every listed record names the asking executive as an assignee.
        self.assertIn('Kiran', res_list.json.get('answer') or '')

    def test_10b_overdue_answers_state_the_delay_and_the_assigned_employee(self):
        from assignees import set_assignees
        conn = _db()
        try:
            set_user_locations(conn, EXEC_ID, [self.hyd_id])
            conn.execute("UPDATE projects SET location_id = ? WHERE id = (SELECT project_id FROM approvals WHERE id = 8)",
                         (self.hyd_id,))
            conn.execute(
                "UPDATE approvals SET current_status = 'Documents Pending', submission_date = NULL, "
                "official_deadline = date(?, '-6 days'), assigned_to_id = ? WHERE id = 8",
                (str(__import__('notifications').app_today()), EXEC_ID))
            set_assignees(conn, 8, [EXEC_ID], assigned_by_name='Test')
            conn.commit()
            code = conn.execute("SELECT approval_code FROM approvals WHERE id = 8").fetchone()[0]
            exec_name = conn.execute("SELECT name FROM users WHERE id = ?", (EXEC_ID,)).fetchone()[0]
        finally:
            conn.close()
        res = self.manager.post('/api/chatbot/ask', json={'question': 'which approvals are overdue'})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertTrue(answer.startswith('### Overdue approvals'), answer)
        self.assertIn(code, answer)
        self.assertIn('- **Delay:** 6 days overdue', answer)
        self.assertIn(f'- **Assigned to:** {exec_name}', answer)
        self.assertEqual(res.json.get('cards'), [])

    def test_10_document_summary_uses_extracted_text(self):
        """Summarize / explain document questions ground on file text, not invented content."""
        import os
        from unittest.mock import patch
        import chatbot_rag
        import verify_system as vs

        self.assertTrue(chatbot_rag.detect_document_intent('summarize the fire NOC document'))
        self.assertTrue(chatbot_rag.detect_document_intent('summary of DOC-2026-901'))
        self.assertFalse(chatbot_rag.detect_document_intent('documents pending'))

        marker = 'HEIGHT CLEARANCE FORTY FIVE METRES PROJECT B'
        stored = 'DOC-2026-901_fire_noc.pdf'
        path = os.path.join(vs.app.config['UPLOAD_FOLDER'], stored)
        with open(path, 'wb') as handle:
            handle.write(vs.make_pdf(marker))

        conn = _db()
        try:
            conn.execute(
                "INSERT INTO documents ("
                "document_code, title, project_id, approval_id, authority_name, category, "
                "document_type, file_path, file_size, version, uploaded_by, upload_date, "
                "verification_status"
                ") VALUES ("
                "'DOC-2026-901', 'Fire NOC Height Clearance', 1, 7, 'AAI', 'NOCs', "
                "'PDF', ?, '1 KB', 'v1.0', 'Test', date('now'), 'Verified'"
                ")",
                (stored,),
            )
            conn.commit()
        finally:
            conn.close()

        captured = {}

        def fake_chat(messages):
            captured['messages'] = messages
            blob = messages[-1]['content']
            self.assertIn('DOC-2026-901', blob)
            self.assertIn(marker, blob)
            self.assertIn('documents', blob.lower())
            return (
                '**DOC-2026-901** — Fire NOC Height Clearance: grants height clearance '
                'of forty five metres for Project B.'
            )

        with patch.object(chatbot_rag, 'get_chat_provider') as mock_provider:
            mock_provider.return_value.chat.side_effect = (
                lambda messages, max_tokens=None: fake_chat(messages)
            )
            mock_provider.return_value.config.max_tokens = 20000
            res = self.exec_hyd.post('/api/chatbot/ask', json={
                'question': 'summarize the Fire NOC document DOC-2026-901',
            })

        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        answer = res.json.get('answer') or ''
        self.assertIn('DOC-2026-901', answer)
        self.assertIn('forty five', answer.lower())
        self.assertEqual(res.json.get('cards') or [], [])
        self.assertIn('DOC-2026-901', res.json.get('cited_document_codes') or [])
        self.assertTrue(captured.get('messages'), 'model should receive document evidence')

        # Warangal exec must not see Hyd-scoped document content.
        with patch.object(chatbot_rag, 'get_chat_provider') as mock_provider:
            mock_provider.return_value.chat.side_effect = (
                lambda messages, max_tokens=None: 'should not run'
            )
            mock_provider.return_value.config.max_tokens = 20000
            denied = self.exec_war.post('/api/chatbot/ask', json={
                'question': 'summarize DOC-2026-901',
            })
        self.assertEqual(denied.status_code, 200, denied.get_data(as_text=True))
        self.assertIn('could not find', (denied.json.get('answer') or '').lower())


if __name__ == '__main__':
    unittest.main()
