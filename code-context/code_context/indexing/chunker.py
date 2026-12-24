"""Symbol-boundary chunking (spec §6).

chunk 0: signature + docstring + decorators (budget 256 tokens)
chunk 1..n: body lines sliced at ~400 tokens with 60-token overlap.

Rules:
- skip chunks < 30 tokens (noise) unless kind == 'class'
- token_count ~= len(text)//4
- embed chunk 0 for every symbol; body chunks only if line span > 80 lines
"""

from __future__ import annotations

from dataclasses import dataclass

_SIG_BUDGET = 256
_BODY_BUDGET = 400
_OVERLAP = 60
_MIN_TOKENS = 30
_BODY_EMBED_MIN_SPAN = 80


def approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class Chunk:
    chunk_index: int
    text: str
    token_count: int
    should_embed: bool


def _split_lines_budget(lines: list[str], budget_tokens: int, overlap_tokens: int) -> list[str]:
    """Greedily pack lines into slices under budget_tokens with token overlap."""
    slices: list[str] = []
    cur: list[str] = []
    cur_tok = 0
    for line in lines:
        lt = approx_tokens(line) + 1
        if cur and cur_tok + lt > budget_tokens:
            slices.append("\n".join(cur))
            # build overlap tail
            tail: list[str] = []
            tail_tok = 0
            for prev in reversed(cur):
                pt = approx_tokens(prev) + 1
                if tail_tok + pt > overlap_tokens:
                    break
                tail.insert(0, prev)
                tail_tok += pt
            cur = tail[:]
            cur_tok = tail_tok
        cur.append(line)
        cur_tok += lt
    if cur:
        slices.append("\n".join(cur))
    return slices


# How many chars of the body to fold into the single embedded "head" chunk. This
# lets one embedding per symbol carry signature + doc + the start of the body — the
# strongest semantic signal — instead of embedding a separate body chunk.
_HEAD_BODY_PREVIEW_CHARS = 600
# Only large symbols get extra body chunks embedded (deep matches). Everything else
# is represented by the single head chunk, which roughly halves total embeddings.
_BODY_EMBED_MIN_SPAN = 60


def chunk_symbol(
    *,
    kind: str,
    signature: str,
    docstring: str | None,
    body_text: str,
    line_span: int,
) -> list[Chunk]:
    """Produce chunks for one symbol.

    Embedding policy (kept lean to bound the embedding tail on big repos):
      - chunk 0 = signature + docstring + a short body preview -> the ONE embedded
        chunk for most symbols (best recall per embedding).
      - body chunks are always stored (for lexical FTS) but only *embedded* when the
        symbol is large (> _BODY_EMBED_MIN_SPAN lines), where deep matches matter.
    """
    chunks: list[Chunk] = []
    body_lines = body_text.splitlines()

    # chunk 0: signature + docstring + a preview of the body (single embed per symbol)
    head_parts = [signature]
    if docstring:
        head_parts.append(docstring.strip())
    if body_lines:
        preview = "\n".join(body_lines[1:])  # skip the signature line itself
        if preview:
            head_parts.append(preview[:_HEAD_BODY_PREVIEW_CHARS])
    head = "\n".join(p for p in head_parts if p)[: _SIG_BUDGET * 4 + _HEAD_BODY_PREVIEW_CHARS]
    chunks.append(Chunk(0, head, approx_tokens(head), should_embed=True))

    # body chunks: stored for lexical search; embedded only for large symbols.
    embed_body = line_span > _BODY_EMBED_MIN_SPAN
    if body_lines:
        for i, slc in enumerate(_split_lines_budget(body_lines, _BODY_BUDGET, _OVERLAP), start=1):
            tok = approx_tokens(slc)
            if tok < _MIN_TOKENS and kind != "class":
                continue
            chunks.append(Chunk(i, slc, tok, should_embed=embed_body))

    return chunks
