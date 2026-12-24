"""Legacy .doc (binary Word) -> markdown, via Word COM automation (Windows only).

The old .doc format has no clean pure-Python reader. When Microsoft Word is installed we
drive it via COM to convert .doc -> .docx into a temp file, then reuse the structured
docx_to_markdown extractor (keeps headings/tables/lists). If Word/COM is unavailable this
returns None so the caller can report the file as skipped rather than crash.
"""

from __future__ import annotations

import os
import tempfile


def doc_to_markdown(path: str) -> str | None:
    try:
        import pythoncom  # type: ignore  # noqa: F401
        import win32com.client  # type: ignore
    except ImportError:
        # fall back to raw COM via comtypes if pywin32 isn't present
        return _via_comtypes(path)
    return _via_pywin32(path)


def _convert_then_extract(docx_path: str) -> str | None:
    from .docx_to_md import docx_to_markdown
    try:
        return docx_to_markdown(docx_path)
    except Exception:  # noqa: BLE001
        return None


def _via_pywin32(path: str) -> str | None:
    import pythoncom  # type: ignore
    import win32com.client  # type: ignore

    pythoncom.CoInitialize()
    word = None
    tmp_docx = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        doc = word.Documents.Open(os.path.abspath(path), ReadOnly=True)
        fd, tmp_docx = tempfile.mkstemp(suffix=".docx")
        os.close(fd)
        # 16 = wdFormatXMLDocument (.docx)
        doc.SaveAs2(os.path.abspath(tmp_docx), FileFormat=16)
        doc.Close(False)
        return _convert_then_extract(tmp_docx)
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            if word is not None:
                word.Quit()
        except Exception:  # noqa: BLE001
            pass
        if tmp_docx and os.path.exists(tmp_docx):
            try:
                os.remove(tmp_docx)
            except OSError:
                pass
        try:
            pythoncom.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass


def _via_comtypes(path: str) -> str | None:
    try:
        import comtypes.client  # type: ignore
    except ImportError:
        return None
    tmp_docx = None
    word = None
    try:
        word = comtypes.client.CreateObject("Word.Application")
        word.Visible = False
        doc = word.Documents.Open(os.path.abspath(path), ReadOnly=True)
        fd, tmp_docx = tempfile.mkstemp(suffix=".docx")
        os.close(fd)
        doc.SaveAs(os.path.abspath(tmp_docx), FileFormat=16)
        doc.Close(False)
        return _convert_then_extract(tmp_docx)
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            if word is not None:
                word.Quit()
        except Exception:  # noqa: BLE001
            pass
        if tmp_docx and os.path.exists(tmp_docx):
            try:
                os.remove(tmp_docx)
            except OSError:
                pass
