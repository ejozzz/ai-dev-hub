"""Best-effort .pdf -> markdown (plain text). PDFs have no reliable structure, so we
extract text only. Prefer the .docx source when both exist (docx keeps headings/lists).

Uses pdfminer.six if installed; otherwise returns None so the caller can skip/report.
"""

from __future__ import annotations


def pdf_to_markdown(path: str) -> str | None:
    try:
        from pdfminer.high_level import extract_text  # type: ignore
    except ImportError:
        return None
    try:
        text = extract_text(path) or ""
    except Exception:  # noqa: BLE001
        return None
    # light cleanup: collapse runs of blank lines, strip trailing spaces
    lines = [ln.rstrip() for ln in text.splitlines()]
    out: list[str] = []
    blank = 0
    for ln in lines:
        if ln.strip() == "":
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(ln)
    return "\n".join(out).strip() + "\n"
