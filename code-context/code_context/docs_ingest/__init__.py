"""Document ingestion: convert office docs (.docx/.doc/.pdf/.md/.txt) to clean markdown for indexing.

These are the UR/CR/SRS documents that describe the business process (screen order,
workflow steps, field rules) that static code analysis cannot derive. We convert them to
clean markdown so they can be indexed as a SEPARATE code-context repo (see docs), keeping
the doc index independent of the code index.
"""

from __future__ import annotations

from .convert import convert_folder
from .ingest import default_out_dir, is_docs_only_dir, run_docs_ingest

__all__ = ["convert_folder", "default_out_dir", "is_docs_only_dir", "run_docs_ingest"]
