"""CLI: convert a folder of .docx/.pdf/.doc/.md/.txt documents into clean .md for indexing.

Usage:
    python -m code_context.docs_ingest.convert <src_dir> <out_dir>

Walks src_dir recursively; converts .docx (preferred) or .pdf to clean markdown,
and copies existing .md and .txt files directly into out_dir. When both a .docx and
a same-named .pdf exist, the .docx wins (it keeps headings/lists/tables). The out_dir
is intended to be indexed as its OWN code-context repo, kept separate from the source-code
repo so doc updates never trigger a code re-index (and vice versa).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .doc_to_md import doc_to_markdown
from .docx_to_md import docx_to_markdown
from .pdf_to_md import pdf_to_markdown


def _safe_stem(name: str) -> str:
    # keep it filesystem-friendly + stable
    return name.strip()


def convert_folder(src_dir: str, out_dir: str) -> dict:
    src = Path(src_dir).expanduser().resolve()
    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    result = {
        "docx": 0, "doc": 0, "pdf": 0, "md": 0, "txt": 0,
        "skipped_pdf_dup": 0, "pdf_no_extractor": 0, "doc_no_word": 0,
        "errors": [], "written": [],
    }

    # index docx/doc stems (relative) so we can skip a pdf that duplicates a Word doc
    word_stems = {p.with_suffix("").as_posix().lower()
                  for p in src.rglob("*.docx")}
    word_stems |= {p.with_suffix("").as_posix().lower()
                   for p in src.rglob("*.doc")}

    for p in sorted(src.rglob("*")):
        if p.is_dir():
            continue
        # Avoid recursing into out_dir if out_dir is located inside src_dir
        try:
            if p.resolve().is_relative_to(out):
                continue
        except (ValueError, AttributeError):
            pass

        suffix = p.suffix.lower()
        rel = p.relative_to(src)

        if suffix == ".docx":
            try:
                md = docx_to_markdown(str(p))
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"{rel}: {exc}")
                continue
            _write(out, rel.with_suffix(".md"), md, result)
            result["docx"] += 1
        elif suffix == ".doc":
            md = doc_to_markdown(str(p))  # via Word COM -> docx -> markdown
            if md is None:
                result["doc_no_word"] += 1
                result["errors"].append(f"{rel}: .doc needs Word (COM) — skipped")
                continue
            _write(out, rel.with_suffix(".md"), md, result)
            result["doc"] += 1
        elif suffix == ".pdf":
            if p.with_suffix("").as_posix().lower() in word_stems:
                result["skipped_pdf_dup"] += 1
                continue
            md = pdf_to_markdown(str(p))
            if md is None:
                result["pdf_no_extractor"] += 1
                continue
            _write(out, rel.with_suffix(".md"), md, result)
            result["pdf"] += 1
        elif suffix in (".md", ".markdown"):
            try:
                target = out / rel
                if target.resolve() != p.resolve():
                    text = p.read_text(encoding="utf-8", errors="replace")
                    _write(out, rel, text, result)
                else:
                    result["written"].append(str(rel.as_posix()))
                result["md"] += 1
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"{rel}: {exc}")
        elif suffix == ".txt":
            try:
                target = out / rel
                if target.resolve() != p.resolve():
                    text = p.read_text(encoding="utf-8", errors="replace")
                    _write(out, rel, text, result)
                else:
                    result["written"].append(str(rel.as_posix()))
                result["txt"] += 1
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"{rel}: {exc}")

    return result


def _write(out: Path, rel_md: Path, md: str, result: dict) -> None:
    target = out / rel_md
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(md, encoding="utf-8")
    result["written"].append(str(rel_md.as_posix()))


def main() -> None:
    if len(sys.argv) < 3:
        print("usage: python -m code_context.docs_ingest.convert <src_dir> <out_dir>")
        raise SystemExit(2)
    res = convert_folder(sys.argv[1], sys.argv[2])
    print(f"docx converted : {res['docx']}")
    print(f"doc converted  : {res['doc']}")
    print(f"pdf converted  : {res['pdf']}")
    print(f"md copied      : {res['md']}")
    print(f"txt copied     : {res['txt']}")
    print(f"pdf skipped (word dup): {res['skipped_pdf_dup']}")
    print(f"pdf no extractor      : {res['pdf_no_extractor']}")
    print(f"doc no word (skipped) : {res['doc_no_word']}")
    if res["errors"]:
        print("errors:")
        for e in res["errors"]:
            print("  ", e)
    print(f"written {len(res['written'])} document files")


if __name__ == "__main__":
    main()
