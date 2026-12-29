"""
Extract readable text from stored CSCD document files for chatbot grounding.

Order of attempts:
  1. Native text (pypdf / DOCX XML / plain text / PyMuPDF text layer)
  2. OCR for scanned PDFs and common images

OCR backends (first available wins):
  - Windows.Media.Ocr via winocr (works on Python 3.15 / Windows)
  - pytesseract if the Tesseract binary is installed
  - rapidocr-onnxruntime when its native wheels exist for the runtime

Never invents content; callers must treat empty extracts as "unavailable".
"""
from __future__ import annotations

import io
import os
import re
import zipfile
from typing import Any, Mapping, Optional
from xml.etree import ElementTree as ET

from database import get_upload_folder

MAX_EXTRACT_CHARS = 12000
MAX_PAGES = 40
MAX_OCR_PAGES = 6
OCR_SCALE = 2.0  # ~144 dpi-ish render for OCR

_OCR_BACKEND: Optional[str] = None  # 'winocr' | 'tesseract' | 'rapidocr' | 'none'
_RAPID_ENGINE = None
_RAPID_FAILED = False


def resolve_stored_path(stored_name: Optional[str]) -> Optional[str]:
    """Absolute path under the configured upload folder, or None if unsafe / missing."""
    if not stored_name or stored_name in ('.', '..') or os.path.basename(stored_name) != stored_name:
        return None
    try:
        root = os.path.normcase(os.path.realpath(get_upload_folder()))
    except Exception:
        return None
    path = os.path.realpath(os.path.join(root, stored_name))
    if os.path.normcase(os.path.dirname(path)) != root or not os.path.isfile(path):
        return None
    return path


def _normalize_whitespace(text: str) -> str:
    text = text.replace('\x00', ' ')
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]{2,}', ' ', text)
    return text.strip()


def _detect_ocr_backend() -> str:
    global _OCR_BACKEND, _RAPID_ENGINE, _RAPID_FAILED
    if _OCR_BACKEND is not None:
        return _OCR_BACKEND

    # Prefer Windows OCR — no native ML wheels required (Python 3.15 friendly).
    try:
        from winocr import recognize_pil_sync  # noqa: F401
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
        if OcrEngine.is_language_supported(Language('en')):
            _OCR_BACKEND = 'winocr'
            return _OCR_BACKEND
    except Exception:
        pass

    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        _OCR_BACKEND = 'tesseract'
        return _OCR_BACKEND
    except Exception:
        pass

    if not _RAPID_FAILED:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _RAPID_ENGINE = RapidOCR()
            _OCR_BACKEND = 'rapidocr'
            return _OCR_BACKEND
        except Exception:
            _RAPID_FAILED = True

    _OCR_BACKEND = 'none'
    return _OCR_BACKEND


def _ocr_with_winocr(image) -> tuple[str, str]:
    from winocr import recognize_pil_sync
    result = recognize_pil_sync(image, lang='en')
    text = ''
    if isinstance(result, dict):
        text = result.get('text') or ''
        if not text and result.get('lines'):
            lines = []
            for line in result['lines']:
                if isinstance(line, dict) and line.get('text'):
                    lines.append(str(line['text']))
                elif isinstance(line, str):
                    lines.append(line)
            text = '\n'.join(lines)
    text = _normalize_whitespace(str(text or ''))
    if not text:
        return '', 'Windows OCR found no readable text in the image.'
    return text, ''


def _ocr_with_tesseract(image) -> tuple[str, str]:
    import pytesseract
    text = _normalize_whitespace(pytesseract.image_to_string(image) or '')
    if not text:
        return '', 'Tesseract OCR found no readable text in the image.'
    return text, ''


def _ocr_with_rapid(image) -> tuple[str, str]:
    import numpy as np
    engine = _RAPID_ENGINE
    if engine is None:
        return '', 'RapidOCR is not available.'
    arr = np.array(image.convert('RGB'))
    result, _ = engine(arr)
    if not result:
        return '', 'OCR found no readable text in the image.'
    lines = []
    for row in result:
        if isinstance(row, (list, tuple)) and len(row) >= 2 and row[1]:
            lines.append(str(row[1]))
    text = _normalize_whitespace('\n'.join(lines))
    if not text:
        return '', 'OCR found no readable text in the image.'
    return text, ''


def _ocr_image_bytes(image_bytes: bytes) -> tuple[str, str]:
    backend = _detect_ocr_backend()
    if backend == 'none':
        return '', (
            'OCR is not available. On Windows install winocr '
            '(pip install winocr), or install Tesseract + pytesseract, '
            'or rapidocr-onnxruntime when wheels exist for this Python.'
        )
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(image_bytes))
    except Exception as exc:
        return '', f'Could not decode image for OCR ({exc}).'

    try:
        if backend == 'winocr':
            return _ocr_with_winocr(image)
        if backend == 'tesseract':
            return _ocr_with_tesseract(image)
        if backend == 'rapidocr':
            return _ocr_with_rapid(image)
    except Exception as exc:
        return '', f'OCR failed ({exc}).'
    return '', f'Unknown OCR backend: {backend}.'


def _ocr_image_path(path: str) -> tuple[str, str]:
    try:
        with open(path, 'rb') as handle:
            return _ocr_image_bytes(handle.read())
    except OSError as exc:
        return '', f'Could not read image ({exc}).'


def _extract_pdf_pypdf(path: str) -> tuple[str, str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        return '', 'PDF text extraction requires the pypdf package.'
    try:
        reader = PdfReader(path, strict=False)
    except Exception as exc:
        return '', f'Could not open PDF ({exc}).'
    parts: list[str] = []
    pages = list(reader.pages)[:MAX_PAGES]
    for page in pages:
        try:
            parts.append(page.extract_text() or '')
        except Exception:
            continue
    text = _normalize_whitespace('\n'.join(parts))
    if not text:
        return '', 'No extractable text (likely a scanned or image-only PDF).'
    return text, ''


def _extract_pdf_mupdf(path: str) -> tuple[str, str]:
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            return '', ''
    try:
        doc = fitz.open(path)
    except Exception as exc:
        return '', f'Could not open PDF with PyMuPDF ({exc}).'
    try:
        parts = []
        for i, page in enumerate(doc):
            if i >= MAX_PAGES:
                break
            try:
                parts.append(page.get_text('text') or '')
            except Exception:
                continue
        text = _normalize_whitespace('\n'.join(parts))
        if text:
            return text, ''
        return '', 'No extractable text (likely a scanned or image-only PDF).'
    finally:
        doc.close()


def _ocr_pdf_pages(path: str) -> tuple[str, str]:
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            return '', (
                'Scanned PDF OCR needs PyMuPDF (pymupdf). Install pymupdf so the app '
                'can render pages for OCR.'
            )
    if _detect_ocr_backend() == 'none':
        return '', (
            'This looks like a scanned PDF. Install winocr (Windows OCR) or '
            'Tesseract so the app can read it.'
        )
    try:
        doc = fitz.open(path)
    except Exception as exc:
        return '', f'Could not open PDF for OCR ({exc}).'
    try:
        page_count = min(len(doc), MAX_OCR_PAGES)
        if page_count <= 0:
            return '', 'PDF has no pages to OCR.'
        parts: list[str] = []
        first_reason = ''
        matrix = fitz.Matrix(OCR_SCALE, OCR_SCALE)
        for i in range(page_count):
            page = doc[i]
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            png_bytes = pix.tobytes('png')
            text, reason = _ocr_image_bytes(png_bytes)
            if text:
                parts.append(text)
            elif reason and not first_reason:
                first_reason = reason
        text = _normalize_whitespace('\n\n'.join(parts))
        if text:
            note = ''
            if len(doc) > MAX_OCR_PAGES:
                note = f' (OCR limited to first {MAX_OCR_PAGES} pages)'
            return text, note.strip()
        return '', first_reason or 'OCR found no readable text in the PDF pages.'
    finally:
        doc.close()


def _extract_pdf(path: str) -> tuple[str, str]:
    """Text layer first; OCR scanned / image-only PDFs when needed."""
    text, reason = _extract_pdf_pypdf(path)
    if text:
        return text, reason
    mupdf_text, mupdf_reason = _extract_pdf_mupdf(path)
    if mupdf_text:
        return mupdf_text, mupdf_reason
    ocr_text, ocr_reason = _ocr_pdf_pages(path)
    if ocr_text:
        return ocr_text, ocr_reason
    return '', ocr_reason or mupdf_reason or reason


def _extract_plain(path: str) -> tuple[str, str]:
    for encoding in ('utf-8', 'utf-16', 'latin-1'):
        try:
            with open(path, 'r', encoding=encoding, errors='ignore') as handle:
                text = _normalize_whitespace(handle.read(MAX_EXTRACT_CHARS * 2))
            if text:
                return text, ''
        except OSError as exc:
            return '', f'Could not read file ({exc}).'
    return '', 'File appears empty.'


def _extract_docx(path: str) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read('word/document.xml')
    except (KeyError, OSError, zipfile.BadZipFile) as exc:
        return '', f'Could not read DOCX ({exc}).'
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        return '', f'Could not parse DOCX XML ({exc}).'
    chunks = [
        node.text for node in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
        if node.text
    ]
    if not chunks:
        chunks = [node.text for node in root.iter() if node.tag.endswith('}t') and node.text]
    text = _normalize_whitespace('\n'.join(chunks))
    if not text:
        return '', 'DOCX had no readable text.'
    return text, ''


def extract_document_text(
    stored_name: Optional[str],
    *,
    document_type: Optional[str] = None,
    max_chars: int = MAX_EXTRACT_CHARS,
) -> dict[str, Any]:
    """
    Return {text, reason, available, truncated, chars}.
    `text` is empty when extraction fails; `reason` explains why.
    """
    path = resolve_stored_path(stored_name)
    if path is None:
        return {
            'text': '',
            'reason': 'File is missing or unavailable on the server.',
            'available': False,
            'truncated': False,
            'chars': 0,
        }

    ext = os.path.splitext(path)[1].lower().lstrip('.')
    claimed = (document_type or '').strip().lower()
    kind = claimed or ext

    if kind in ('pdf',) or ext == 'pdf':
        text, reason = _extract_pdf(path)
    elif kind in ('docx',) or ext == 'docx':
        text, reason = _extract_docx(path)
    elif kind in ('txt', 'text', 'csv', 'log', 'md') or ext in ('txt', 'csv', 'log', 'md'):
        text, reason = _extract_plain(path)
    elif kind in ('png', 'jpg', 'jpeg', 'webp', 'tif', 'tiff', 'bmp') or ext in (
        'png', 'jpg', 'jpeg', 'webp', 'tif', 'tiff', 'bmp'
    ):
        text, reason = _ocr_image_path(path)
    elif kind in ('gif', 'dwg', 'xlsx', 'xls') or ext in ('gif', 'dwg', 'xlsx', 'xls'):
        return {
            'text': '',
            'reason': f'No text extraction for .{ext or kind} files. Open/download the file instead.',
            'available': True,
            'truncated': False,
            'chars': 0,
        }
    else:
        text, reason = _extract_plain(path)
        if not text and ext == 'pdf':
            text, reason = _extract_pdf(path)
        if not text and not reason:
            reason = f'Unsupported or empty file type (.{ext or kind}).'

    truncated = False
    if text and len(text) > max_chars:
        text = text[:max_chars].rsplit(' ', 1)[0] + '…'
        truncated = True

    return {
        'text': text,
        'reason': reason if not text else ('Truncated for length.' if truncated else (reason or '')),
        'available': True,
        'truncated': truncated,
        'chars': len(text),
    }


def document_excerpt_for_prompt(doc: Mapping[str, Any], extract: Mapping[str, Any]) -> dict[str, Any]:
    """Compact document evidence for the LLM — never includes file_path."""
    return {
        'document_code': doc.get('document_code'),
        'title': doc.get('title'),
        'category': doc.get('category'),
        'document_type': doc.get('document_type'),
        'verification_status': doc.get('verification_status'),
        'project': doc.get('project_name'),
        'project_code': doc.get('project_code'),
        'approval_code': doc.get('approval_code'),
        'authority': doc.get('authority_name'),
        'uploaded_by': doc.get('uploaded_by'),
        'upload_date': doc.get('upload_date'),
        'text_available': bool(extract.get('text')),
        'extract_reason': extract.get('reason') or None,
        'truncated': bool(extract.get('truncated')),
        'excerpt': extract.get('text') or '',
    }
