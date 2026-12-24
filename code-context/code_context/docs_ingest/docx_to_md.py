"""Convert a .docx to clean markdown, preserving the structure that matters for search.

A .docx is a zip whose word/document.xml holds the body as a sequence of paragraphs
(<w:p>) and tables (<w:tbl>). We DON'T need a full Word renderer — we need the readable
text with structure intact:
  * heading level  (w:pStyle val="Heading1|Heading2|..."/"Title") -> #, ##, ### ...
  * numbered/bulleted lists (w:numPr present)                     -> "1. " / "- "
  * tables (w:tbl)                                                -> markdown tables
  * plain paragraphs                                             -> text lines

Everything else (rsid, fonts, colors, table borders) is dropped. Uses only stdlib
(zipfile + xml.etree), so no new dependency and it works in the frozen engine too.

Why structure matters here: the UR docs encode the WORKFLOW ORDER as numbered lists
(Application Initiation -> ... -> Order Processing -> ... -> Disbursement). Preserving the
list + heading structure is exactly what makes "which step comes first" searchable.
"""

from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree as ET

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS = {"w": _W}


def _q(tag: str) -> str:
    return f"{{{_W}}}{tag}"


def _para_text(p: ET.Element) -> str:
    """Concatenate all text runs in a paragraph, honoring tabs and breaks."""
    parts: list[str] = []
    for node in p.iter():
        tag = node.tag
        if tag == _q("t"):
            parts.append(node.text or "")
        elif tag == _q("tab"):
            parts.append("\t")
        elif tag in (_q("br"), _q("cr")):
            parts.append(" ")
    return "".join(parts).strip()


def _heading_level(p: ET.Element) -> int | None:
    """Return markdown heading level (1..6) if the paragraph uses a Heading/Title style."""
    ppr = p.find(_q("pPr"))
    if ppr is None:
        return None
    style = ppr.find(_q("pStyle"))
    if style is None:
        return None
    val = (style.get(_q("val")) or "").lower()
    if val in ("title",):
        return 1
    m = re.match(r"heading(\d+)", val)
    if m:
        return min(6, int(m.group(1)))
    return None


def _is_list_item(p: ET.Element) -> bool:
    ppr = p.find(_q("pPr"))
    return ppr is not None and ppr.find(_q("numPr")) is not None


def _list_is_numbered(p: ET.Element) -> bool:
    """Heuristic: numbered if a numId is present (we can't fully resolve numbering.xml
    without more work, so we treat all list items uniformly as ordered when a numId
    exists — good enough to preserve the 1/2/3 workflow order visually)."""
    ppr = p.find(_q("pPr"))
    if ppr is None:
        return False
    numpr = ppr.find(_q("numPr"))
    if numpr is None:
        return False
    return numpr.find(_q("numId")) is not None


def _table_to_md(tbl: ET.Element) -> list[str]:
    """Render a <w:tbl> as markdown table rows (first row treated as header)."""
    rows: list[list[str]] = []
    for tr in tbl.findall(_q("tr")):
        cells: list[str] = []
        for tc in tr.findall(_q("tc")):
            cell_text = " ".join(
                _para_text(p) for p in tc.findall(_q("p"))).strip()
            cell_text = cell_text.replace("|", "\\|").replace("\n", " ")
            cells.append(cell_text)
        if cells:
            rows.append(cells)
    if not rows:
        return []
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |",
           "| " + " | ".join(["---"] * width) + " |"]
    for r in rows[1:]:
        out.append("| " + " | ".join(r) + " |")
    return out


def docx_to_markdown(path: str) -> str:
    """Convert a .docx file to a markdown string."""
    with zipfile.ZipFile(path) as z:
        try:
            xml = z.read("word/document.xml")
        except KeyError:
            return ""  # not a normal docx
    root = ET.fromstring(xml)
    body = root.find(_q("body"))
    if body is None:
        return ""

    lines: list[str] = []
    ordered_counter = 0

    for child in list(body):
        tag = child.tag
        if tag == _q("p"):
            text = _para_text(child)
            lvl = _heading_level(child)
            if lvl is not None:
                if text:
                    lines.append("")
                    lines.append("#" * lvl + " " + text)
                    lines.append("")
                ordered_counter = 0
                continue
            if _is_list_item(child):
                if _list_is_numbered(child):
                    ordered_counter += 1
                    if text:
                        lines.append(f"{ordered_counter}. {text}")
                else:
                    if text:
                        lines.append(f"- {text}")
                continue
            # plain paragraph
            ordered_counter = 0
            if text:
                lines.append(text)
        elif tag == _q("tbl"):
            ordered_counter = 0
            md = _table_to_md(child)
            if md:
                lines.append("")
                lines.extend(md)
                lines.append("")

    # collapse 3+ blank lines to 1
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
