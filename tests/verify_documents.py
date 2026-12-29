"""
Tests for document upload, preview and download.

Isolated exactly like verify_system.py and verify_auth.py: importing this module creates a
temporary directory and points CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the
application is imported, every test starts from a freshly seeded temporary database, and the
directory is deleted afterwards. The original database and uploads, and the development
database and uploads, are never opened. The sample files are built in the tests (a genuine PDF,
PNG and JPEG); the seeded mock ".pdf" files are used only to show they are NOT treated as PDFs.

Run:  python verify_documents.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import io
import os
import sys
import unittest

import verify_system as vs
from verify_auth import AuthTestCase, EXEC_ID

app = vs.app
app_module = sys.modules['app']
UPLOADS = vs._TEMP_UPLOADS

DOCX_BYTES = b'PK\x03\x04' + bytes(range(256))          # a ZIP container, like DOCX and XLSX
DWG_BYTES = b'AC1027\x00\x00\x00\x00' + bytes(range(200))


def stored_files():
    return set(os.listdir(UPLOADS))


class DocumentTestCase(AuthTestCase):
    def setUp(self):
        super().setUp()
        self._clients = {}

    def client_for(self, username):
        if username not in self._clients:
            self._clients[username] = self.as_user(username)
        return self._clients[username]

    def upload(self, username, content, filename, **fields):
        return vs.post_document(self.client_for(username), content, filename, **fields)

    def doc_count(self):
        return self.one('SELECT COUNT(*) FROM documents')[0]

    def log_count(self):
        return self.one('SELECT COUNT(*) FROM activity_logs')[0]

    def upload_ok(self, content, filename, username='legal_manager', **fields):
        res = self.upload(username, content, filename, **fields)
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        return res.json['id']

    def preview(self, doc_id, username='legal_manager'):
        res = self.client_for(username).get(f'/api/documents/{doc_id}/preview')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return res.json

    def assert_no_server_path(self, text):
        for needle in (vs._TEMP_DIR, vs._TEMP_DIR.replace('\\', '\\\\'), os.path.basename(vs._TEMP_DIR), 'file_path'):
            self.assertNotIn(needle, text)


# ============================================================================
# Preview
# ============================================================================
class TestPreview(DocumentTestCase):
    def test_01_genuine_pdf_is_served_inline_with_its_own_bytes(self):
        pdf = vs.make_pdf('Preview me')
        doc_id = self.upload_ok(pdf, 'Report.pdf')
        info = self.preview(doc_id)
        self.assertEqual(info['preview']['mode'], 'pdf')
        self.assertTrue(info['preview']['file_available'])
        self.assertEqual(info['preview']['content_url'], f'/api/documents/{doc_id}/preview/content')
        self.assertNotIn('preview_content', info)

        res = self.client_for('legal_manager').get(info['preview']['content_url'])
        try:
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.mimetype, 'application/pdf')
            self.assertEqual(res.data, pdf)                      # the original bytes, untouched
            self.assertTrue(res.data.startswith(b'%PDF-') and res.data.rstrip().endswith(b'%%EOF'))
            self.assertTrue(res.headers['Content-Disposition'].startswith('inline'))
            self.assertEqual(res.headers['X-Content-Type-Options'], 'nosniff')
            self.assertIn("default-src 'none'", res.headers['Content-Security-Policy'])
            self.assertEqual(res.headers['Cache-Control'], 'no-store')
        finally:
            res.close()

    def test_02_png_and_jpeg_are_served_inline(self):
        cases = [(vs.make_png(), 'Site.png', 'image/png', b'\x89PNG\r\n\x1a\n'),
                 (vs.JPEG_BYTES, 'Photo.jpg', 'image/jpeg', b'\xff\xd8\xff'),
                 (vs.JPEG_BYTES, 'SCAN.JPEG', 'image/jpeg', b'\xff\xd8\xff'),
                 (vs.make_png(8, 8), 'UPPER.PNG', 'image/png', b'\x89PNG\r\n\x1a\n')]
        for content, name, mime, magic in cases:
            doc_id = self.upload_ok(content, name)
            info = self.preview(doc_id)['preview']
            self.assertEqual(info['mode'], 'image', name)
            res = self.client_for('legal_manager').get(info['content_url'])
            try:
                self.assertEqual(res.status_code, 200, name)
                self.assertEqual(res.mimetype, mime, name)
                self.assertEqual(res.data, content, name)
                self.assertTrue(res.data.startswith(magic), name)
                self.assertEqual(res.headers['X-Content-Type-Options'], 'nosniff')
            finally:
                res.close()

    def test_03_docx_xlsx_dwg_get_a_clear_unsupported_response_and_a_download(self):
        cases = [(DOCX_BYTES, 'Agreement.docx', 'DOCX',
                  'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
                 (DOCX_BYTES, 'Fees.XLSX', 'XLSX',
                  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                 (DWG_BYTES, 'Layout.dwg', 'DWG', 'application/acad')]
        for content, name, label, mime in cases:
            doc_id = self.upload_ok(content, name)
            info = self.preview(doc_id)['preview']
            self.assertEqual(info['mode'], 'unsupported', name)
            self.assertNotIn('content_url', info)
            self.assertTrue(info['file_available'])
            self.assertIn('Preview is not available', info['reason'])
            self.assertIn(f'.{label}', info['reason'])
            # The inline route refuses it and never shows its bytes.
            res = self.client_for('legal_manager').get(f'/api/documents/{doc_id}/preview/content')
            self.assertEqual(res.status_code, 415, name)
            self.assertNotIn(b'PK\x03\x04', res.data)
            self.assertIn('error', res.json)
            # ...but it downloads, intact, under its own name.
            dl = self.client_for('legal_manager').get(f'/api/documents/{doc_id}/download')
            try:
                self.assertEqual(dl.status_code, 200, name)
                self.assertEqual(dl.data, content, name)
                self.assertEqual(dl.mimetype, mime, name)
                self.assertEqual(dl.headers['Content-Disposition'], f'attachment; filename={name}')
            finally:
                dl.close()

    def test_04_uploaded_html_and_svg_never_run_in_the_app(self):
        for name, body in (('page.html', b'<html><script>alert(1)</script></html>'),
                           ('image.svg', b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'),
                           ('run.js', b'alert(1)')):
            doc_id = self.upload_ok(body, name)
            info = self.preview(doc_id)['preview']
            self.assertEqual(info['mode'], 'unsupported', name)
            inline = self.client_for('legal_manager').get(f'/api/documents/{doc_id}/preview/content')
            self.assertEqual(inline.status_code, 415, name)
            self.assertNotIn(b'<script', inline.data)
            dl = self.client_for('legal_manager').get(f'/api/documents/{doc_id}/download')
            try:
                self.assertEqual(dl.mimetype, 'application/octet-stream', name)
                self.assertTrue(dl.headers['Content-Disposition'].startswith('attachment'), name)
                self.assertEqual(dl.headers['X-Content-Type-Options'], 'nosniff')
            finally:
                dl.close()

    def test_05_mock_pdf_files_are_not_presented_as_pdfs(self):
        mock = self.one("SELECT id, file_path FROM documents WHERE lower(file_path) LIKE '%.pdf' ORDER BY id")
        with open(os.path.join(UPLOADS, mock['file_path']), 'rb') as handle:
            self.assertFalse(handle.read(1024).startswith(b'%PDF'), 'seed premise: the mock .pdf is plain text')
        info = self.preview(mock['id'])['preview']
        self.assertEqual(info['mode'], 'invalid')
        self.assertIn('not a valid PDF', info['reason'])
        self.assertEqual(self.client_for('legal_manager').get(f"/api/documents/{mock['id']}/preview/content").status_code, 415)
        # Still downloadable as the attachment it is.
        dl = self.client_for('legal_manager').get(f"/api/documents/{mock['id']}/download")
        try:
            self.assertEqual(dl.status_code, 200)
            self.assertTrue(dl.headers['Content-Disposition'].startswith('attachment'))
        finally:
            dl.close()

    def test_06_a_pdf_renamed_to_another_extension_is_not_previewed_as_one(self):
        doc_id = self.upload_ok(vs.make_pdf(), 'scan.dat')
        self.assertEqual(self.preview(doc_id)['preview']['mode'], 'unsupported')
        self.assertEqual(self.client_for('legal_manager').get(f'/api/documents/{doc_id}/preview/content').status_code, 415)

    def test_07_signature_detection(self):
        sniff = app_module.sniff_format
        self.assertEqual(sniff(vs.make_pdf()), 'pdf')
        self.assertEqual(sniff(b'\r\n' + vs.make_pdf()), 'pdf')              # a PDF may start with a little junk
        self.assertIsNone(sniff(b'x' * 2000 + b'%PDF-1.4'))                  # but not a kilobyte in
        self.assertEqual(sniff(vs.make_png()), 'png')
        self.assertEqual(sniff(vs.JPEG_BYTES), 'jpeg')
        for not_an_image in (b'', b'plain text', DOCX_BYTES, DWG_BYTES, b'GIF89a....', b'<html>'):
            self.assertIsNone(sniff(not_an_image))


# ============================================================================
# Download
# ============================================================================
class TestDownload(DocumentTestCase):
    def test_01_original_name_and_extension_are_kept_including_uppercase(self):
        pdf = vs.make_pdf()
        for original, expected in (('Site Plan.PDF', 'Site_Plan.PDF'), ('lower.pdf', 'lower.pdf'),
                                   ('Mixed.Pdf', 'Mixed.Pdf'), ('Drawing.Dwg', 'Drawing.Dwg')):
            content = pdf if original.lower().endswith('pdf') else DWG_BYTES
            doc_id = self.upload_ok(content, original)
            dl = self.client_for('legal_exec').get(f'/api/documents/{doc_id}/download')
            try:
                self.assertEqual(dl.status_code, 200, original)
                self.assertEqual(dl.data, content, original)
                disposition = dl.headers['Content-Disposition']
                self.assertTrue(disposition.startswith('attachment'), original)
                self.assertEqual(disposition, f'attachment; filename={expected}', original)
            finally:
                dl.close()

    def test_02_pdf_download_has_the_pdf_content_type(self):
        doc_id = self.upload_ok(vs.make_pdf(), 'Report.PDF')
        dl = self.client_for('legal_exec').get(f'/api/documents/{doc_id}/download')
        try:
            self.assertEqual(dl.mimetype, 'application/pdf')
            self.assertEqual(dl.headers['X-Content-Type-Options'], 'nosniff')
        finally:
            dl.close()

    def test_03_head_request_works_and_reports_a_missing_file(self):
        pdf = vs.make_pdf()
        doc_id = self.upload_ok(pdf, 'Report.pdf')
        client = self.client_for('legal_manager')
        head = client.head(f'/api/documents/{doc_id}/download')
        self.assertEqual(head.status_code, 200)
        head.close()
        # A missing file answers a HEAD with 404 too (the browser's pre-check relies on it).
        self.execute("UPDATE documents SET file_path='gone.pdf' WHERE id=?", (doc_id,))
        gone = client.head(f'/api/documents/{doc_id}/download')
        self.assertEqual(gone.status_code, 404)
        gone.close()

    def test_04_stored_name_is_not_exposed_and_original_name_is_recovered(self):
        doc_id = self.upload_ok(vs.make_pdf(), 'Original Name.pdf')
        stored = self.one('SELECT file_path FROM documents WHERE id=?', (doc_id,))['file_path']
        self.assertTrue(stored.endswith('_Original_Name.pdf'))
        listing = self.client_for('legal_manager').get('/api/documents')
        self.assertNotIn('file_path', listing.get_data(as_text=True))
        entry = next(d for d in listing.json if d['id'] == doc_id)
        self.assertTrue(entry['file_available'])
        detail = self.client_for('legal_manager').get(f"/api/approvals/{self.one('SELECT approval_id FROM documents WHERE approval_id IS NOT NULL ORDER BY id')[0]}")
        self.assertNotIn('file_path', detail.get_data(as_text=True))


# ============================================================================
# Missing files: reported honestly, never fabricated
# ============================================================================
class TestMissingFiles(DocumentTestCase):
    def assert_unavailable_everywhere(self, doc_id, before):
        client = self.client_for('legal_manager')
        info = self.preview(doc_id)['preview']
        self.assertEqual(info['mode'], 'unavailable')
        self.assertFalse(info['file_available'])
        self.assertIn('not available', info['reason'])
        for url in (f'/api/documents/{doc_id}/preview/content', f'/api/documents/{doc_id}/download'):
            res = client.get(url)
            self.assertEqual(res.status_code, 404, url)
            self.assert_no_server_path(res.get_data(as_text=True))
            self.assertIn('not available', res.json['error'])
        listed = next(d for d in client.get('/api/documents').json if d['id'] == doc_id)
        self.assertFalse(listed['file_available'])
        self.assertEqual(stored_files(), before, 'a request created or changed a file')

    def test_01_deleted_file_returns_404_and_is_not_recreated(self):
        doc_id = self.upload_ok(vs.make_pdf(), 'Vanishing.pdf')
        stored = self.one('SELECT file_path FROM documents WHERE id=?', (doc_id,))['file_path']
        os.remove(os.path.join(UPLOADS, stored))
        before = stored_files()
        self.assert_unavailable_everywhere(doc_id, before)
        self.assertFalse(os.path.exists(os.path.join(UPLOADS, stored)))

    def test_02_record_pointing_at_a_missing_file(self):
        self.execute("UPDATE documents SET file_path='DOC-2026-999_never_existed.pdf' WHERE id=1")
        self.assert_unavailable_everywhere(1, stored_files())

    def test_03_stored_names_that_try_to_leave_the_uploads_folder_are_unavailable(self):
        outside = os.path.join(vs._TEMP_DIR, 'secret.txt')
        with open(outside, 'wb') as handle:
            handle.write(b'not for download')
        for bad in ('../secret.txt', '..\\secret.txt', outside, 'sub/../../secret.txt', '..', ''):
            self.execute('UPDATE documents SET file_path=? WHERE id=1', (bad,))
            before = stored_files()
            self.assert_unavailable_everywhere(1, before)
        os.remove(outside)

    def test_04_missing_document_record_is_404(self):
        client = self.client_for('legal_manager')
        for url in ('/api/documents/999999/preview', '/api/documents/999999/preview/content',
                    '/api/documents/999999/download'):
            self.assertEqual(client.get(url).status_code, 404, url)


# ============================================================================
# Upload validation
# ============================================================================
class TestUploadValidation(DocumentTestCase):
    def assert_rejected(self, res, status=400, field=None):
        self.assertEqual(res.status_code, status, res.get_data(as_text=True))
        self.assertIn('error', res.json)
        if field:
            self.assertEqual(res.json.get('field'), field)
        self.assert_no_server_path(res.get_data(as_text=True))

    def assert_nothing_stored(self, docs, logs, files):
        self.assertEqual(self.doc_count(), docs, 'a document record was created')
        self.assertEqual(self.log_count(), logs, 'an activity log entry was written')
        self.assertEqual(stored_files(), files, 'a file was created')

    def snapshot(self):
        return self.doc_count(), self.log_count(), stored_files()

    def test_01_upload_without_a_file_is_rejected(self):
        client = self.client_for('legal_manager')
        snap = self.snapshot()
        self.assert_rejected(vs.post_document(client, None, None), field='file')                      # no file part
        res = client.post('/api/documents', data={**vs.upload_form(None, None), 'file': (io.BytesIO(b'abc'), '')},   # empty filename
                          content_type='multipart/form-data')
        self.assert_rejected(res, field='file')
        self.assert_rejected(client.post('/api/documents', json={'project_id': 1, 'title': 'No file'}), field='file')
        self.assert_nothing_stored(*snap)

    def test_02_empty_file_is_rejected(self):
        snap = self.snapshot()
        self.assert_rejected(self.upload('legal_manager', b'', 'empty.pdf'), field='file')
        self.assert_nothing_stored(*snap)

    def test_03_content_that_does_not_match_the_extension_is_rejected(self):
        snap = self.snapshot()
        cases = [(b'This is just text, not a PDF.', 'fake.pdf'),
                 (b'<html><script>alert(1)</script></html>', 'sneaky.PDF'),
                 (vs.make_png(), 'png-as.jpg'),
                 (vs.make_pdf(), 'pdf-as.png'),
                 (vs.JPEG_BYTES, 'jpeg-as.pdf'),
                 (DOCX_BYTES, 'zip-as.jpeg')]
        for content, name in cases:
            res = self.upload('legal_manager', content, name)
            self.assert_rejected(res, field='file')
            self.assertIn('not a valid', res.json['error'], name)
        self.assert_nothing_stored(*snap)

    def test_04_field_validation(self):
        snap = self.snapshot()
        pdf = vs.make_pdf()
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', title='   '), field='title')
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', title='x' * 201), field='title')
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', category='Secret Stuff'), field='category')
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', project_id=999999), status=404, field='project_id')
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', project_id='abc'), field='project_id')
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', approval_id=999999), status=404)
        self.assert_rejected(self.upload('legal_manager', pdf, 'a.pdf', approval_id='abc'), field='approval_id')
        self.assert_nothing_stored(*snap)

    def test_05_file_names_are_made_safe(self):
        pdf = vs.make_pdf()
        for original, expected in (('../../evil.pdf', 'evil.pdf'), ('..\\..\\evil2.pdf', 'evil2.pdf'),
                                   ('my plan (final).pdf', 'my_plan_final.pdf'),
                                   ('\u65e5\u672c\u8a9e.pdf', 'document.pdf'),
                                   ('a' * 300 + '.pdf', None)):
            doc_id = self.upload_ok(pdf, original)
            stored = self.one('SELECT file_path FROM documents WHERE id=?', (doc_id,))['file_path']
            self.assertEqual(os.path.basename(stored), stored, original)
            self.assertTrue(os.path.isfile(os.path.join(UPLOADS, stored)), original)
            self.assertTrue(stored.endswith('.pdf'), original)
            self.assertLessEqual(len(stored), 175, original)
            if expected:
                self.assertTrue(stored.endswith('_' + expected), (original, stored))

    def test_06_unknown_but_harmless_types_are_still_accepted_as_before(self):
        # The existing behaviour is kept: any file type may be stored. Only PDF/PNG/JPEG are ever
        # shown inline, and only after their content is checked.
        for name, body in (('notes.txt', b'plain notes'), ('data.csv', b'a,b\n1,2\n'), ('bundle.zip', DOCX_BYTES)):
            doc_id = self.upload_ok(body, name)
            self.assertEqual(self.preview(doc_id)['preview']['mode'], 'unsupported', name)

    def test_07_project_level_upload_without_an_approval_works(self):
        # The browser form omits approval_id for "General Project Document"; this used to fail with a 415.
        res = self.upload('legal_manager', vs.make_pdf(), 'general.pdf', title='General project document')
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        row = self.one('SELECT approval_id, document_type, verification_status, uploaded_by FROM documents WHERE id=?', (res.json['id'],))
        self.assertIsNone(row['approval_id'])
        self.assertEqual((row['document_type'], row['verification_status'], row['uploaded_by']), ('PDF', 'Pending', 'Pooja Nambiar'))

    def test_08_real_size_is_recorded_and_activity_is_logged(self):
        pdf = vs.make_pdf('x' * 3000)
        doc_id = self.upload_ok(pdf, 'Sized.pdf')
        row = self.one('SELECT file_size, file_path FROM documents WHERE id=?', (doc_id,))
        self.assertEqual(row['file_size'], f'{round(len(pdf) / 1024, 1)} KB')
        self.assertEqual(os.path.getsize(os.path.join(UPLOADS, row['file_path'])), len(pdf))
        log = self.one("SELECT user_name, action_type FROM activity_logs WHERE action_type='DOCUMENT_UPLOAD' ORDER BY id DESC")
        self.assertEqual(log['user_name'], 'Pooja Nambiar')

    def test_09_an_existing_file_is_never_overwritten(self):
        next_code = f"DOC-2026-{(self.one('SELECT MAX(id) FROM documents')[0] or 0) + 1:03d}"
        orphan = os.path.join(UPLOADS, f'{next_code}_Plan.pdf')
        with open(orphan, 'wb') as handle:
            handle.write(b'ORPHAN - must survive')
        doc_id = self.upload_ok(vs.make_pdf(), 'Plan.pdf')
        with open(orphan, 'rb') as handle:
            self.assertEqual(handle.read(), b'ORPHAN - must survive')
        stored = self.one('SELECT file_path FROM documents WHERE id=?', (doc_id,))['file_path']
        self.assertNotEqual(stored, f'{next_code}_Plan.pdf')
        # It still downloads under the name the user uploaded, and previews as a PDF.
        dl = self.client_for('legal_manager').get(f'/api/documents/{doc_id}/download')
        try:
            self.assertEqual(dl.headers['Content-Disposition'], 'attachment; filename=Plan.pdf')
        finally:
            dl.close()
        self.assertEqual(self.preview(doc_id)['preview']['mode'], 'pdf')

    def test_10_oversized_upload_is_refused_cleanly(self):
        client = self.client_for('legal_manager')
        snap = self.snapshot()
        original = app.config['MAX_CONTENT_LENGTH']
        app.config['MAX_CONTENT_LENGTH'] = 2048
        try:
            res = vs.post_document(client, vs.make_pdf('y' * 6000), 'Big.pdf')
        finally:
            app.config['MAX_CONTENT_LENGTH'] = original
        self.assert_rejected(res, status=413)
        self.assertIn('50 MB', res.json['error'])
        self.assert_nothing_stored(*snap)
        self.assertEqual(app.config['MAX_CONTENT_LENGTH'], 50 * 1024 * 1024)

    def test_11_a_failed_save_leaves_no_file_and_no_record(self):
        client = self.client_for('legal_manager')
        snap = self.snapshot()
        real_execute = app_module.get_db_connection

        class Boom(Exception):
            pass

        # Make the database insert fail after the file was written: the new file must be removed.
        failing = {'on': True}

        def failing_connection(*args, **kwargs):
            conn = real_execute(*args, **kwargs)

            class Wrapper:
                def __init__(self, inner):
                    self._inner = inner

                def cursor(self):
                    return CursorWrapper(self._inner.cursor())

                def __getattr__(self, name):
                    return getattr(self._inner, name)

            class CursorWrapper:
                def __init__(self, inner):
                    self._inner = inner

                def execute(self, sql, params=()):
                    if failing['on'] and 'INSERT INTO documents' in sql:
                        raise Boom('simulated failure')
                    return self._inner.execute(sql, params)

                def __getattr__(self, name):
                    return getattr(self._inner, name)

            return Wrapper(conn)

        app_module.get_db_connection = failing_connection
        try:
            res = vs.post_document(client, vs.make_pdf(), 'Doomed.pdf')
        finally:
            app_module.get_db_connection = real_execute
        self.assertEqual(res.status_code, 500)
        self.assertIn('Nothing was stored', res.json['error'])
        self.assert_no_server_path(res.get_data(as_text=True))
        self.assert_nothing_stored(*snap)


# ============================================================================
# Roles and access
# ============================================================================
class TestDocumentAccess(DocumentTestCase):
    def test_01_login_is_required_for_every_document_route(self):
        doc_id = self.upload_ok(vs.make_pdf(), 'Private.pdf')
        anon = self.anonymous()
        for url in ('/api/documents', f'/api/documents/{doc_id}/preview',
                    f'/api/documents/{doc_id}/preview/content', f'/api/documents/{doc_id}/download'):
            res = anon.get(url)
            self.assertEqual(res.status_code, 401, url)
            self.assertNotIn(b'%PDF', res.data)
        self.assertEqual(anon.post('/api/documents', data=vs.upload_form(vs.make_pdf(), 'a.pdf'),
                                   content_type='multipart/form-data').status_code, 401)

    def test_02_every_role_can_view_and_download_what_the_approval_page_already_shows(self):
        pdf = vs.make_pdf()
        doc_id = self.upload_ok(pdf, 'Shared.pdf', approval_id=1)
        for username in ('admin', 'legal_manager', 'legal_exec'):
            client = self.client_for(username)
            self.assertEqual(self.preview(doc_id, username)['preview']['mode'], 'pdf', username)
            content = client.get(f'/api/documents/{doc_id}/preview/content')
            self.assertEqual(content.data, pdf, username)
            content.close()
            dl = client.get(f'/api/documents/{doc_id}/download')
            self.assertEqual(dl.data, pdf, username)
            dl.close()
            self.assertIn(doc_id, [d['id'] for d in client.get('/api/documents').json], username)

    def test_03_anonymous_cannot_upload_and_nothing_is_stored(self):
        snap = (self.doc_count(), stored_files())
        res = self.anonymous().post('/api/documents', data=vs.upload_form(vs.make_pdf(), 'nope.pdf'),
                                    content_type='multipart/form-data')
        self.assertEqual(res.status_code, 401)
        self.assertEqual((self.doc_count(), stored_files()), snap)

    def test_04_executive_uploads_only_to_their_own_approvals_and_nothing_is_stored_otherwise(self):
        own = self.one('SELECT id FROM approvals WHERE assigned_to_id=? ORDER BY id', (EXEC_ID,))['id']
        other = self.one('SELECT id FROM approvals WHERE assigned_to_id IS NULL OR assigned_to_id<>? ORDER BY id', (EXEC_ID,))['id']
        snap = (self.doc_count(), stored_files())
        denied = self.upload('legal_exec', vs.make_pdf(), 'x.pdf', approval_id=other)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual((self.doc_count(), stored_files()), snap)
        allowed = self.upload('legal_exec', vs.make_pdf(), 'mine.pdf', approval_id=own)
        self.assertEqual(allowed.status_code, 201)
        self.assertEqual(self.one('SELECT uploaded_by FROM documents WHERE id=?', (allowed.json['id'],))['uploaded_by'],
                         'Kiran Kumar Reddy')

    def test_05_admin_and_manager_can_upload_to_any_approval(self):
        for username in ('admin', 'legal_manager'):
            self.assertEqual(self.upload(username, vs.make_pdf(), f'{username}.pdf', approval_id=1).status_code, 201, username)

    def test_06_verify_and_delete_rules_are_unchanged(self):
        doc_id = self.upload_ok(vs.make_pdf(), 'Rules.pdf', username='legal_exec')
        self.assertEqual(self.client_for('legal_exec').patch(f'/api/documents/{doc_id}/verify',
                                                              json={'verification_status': 'Verified'}).status_code, 403)
        self.assertEqual(self.anonymous().delete(f'/api/documents/{doc_id}').status_code, 401)
        self.assertEqual(self.client_for('legal_manager').patch(f'/api/documents/{doc_id}/verify',
                                                                 json={'verification_status': 'Verified'}).status_code, 200)
        stored = self.one('SELECT file_path FROM documents WHERE id=?', (doc_id,))['file_path']
        self.assertEqual(self.client_for('legal_exec').delete(f'/api/documents/{doc_id}').status_code, 200)
        # Removing a record never deletes a stored file (unchanged behaviour).
        self.assertTrue(os.path.exists(os.path.join(UPLOADS, stored)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
