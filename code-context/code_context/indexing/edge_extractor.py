"""Resolve imports + calls into edge rows (spec §5.3).

Resolution runs against the current DB symbol/file tables. It is executed after
symbols for the dirty set have been (re)written, so name lookups see fresh data.

Call resolution order (§5.3):
  1. local symbols in the same file
  2. imported names' source symbols
  3. attribute calls -> method of matching class name
  4. unresolved -> edge with dst_symbol_id=NULL, kind='references'

Import -> path via the file index (handles __init__.py, index.ts, foo vs foo/index).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import PurePosixPath

from ..parsers.base import ParsedFile, RawCall


@dataclass
class EdgeRow:
    src_symbol_id: int | None
    src_file_id: int
    dst_symbol_id: int | None
    dst_file_id: int | None
    kind: str


class SymbolIndex:
    """In-memory view over the DB symbols/files for fast resolution."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        # file path -> file_id
        self.path_to_file: dict[str, int] = {}
        self.file_to_path: dict[int, str] = {}
        # (file_id, simple_name) -> symbol_id  (first/topmost wins)
        self.local: dict[tuple[int, str], int] = {}
        # simple_name -> list[symbol_id]  (global fallback)
        self.by_name: dict[str, list[int]] = {}
        # symbol_id -> (file_id, name, kind, line_start)
        self.sym_meta: dict[int, tuple[int, str, str, int]] = {}
        # symbol_id -> parent_id (enclosing class/function)
        self.parent_of: dict[int, int | None] = {}
        # class_symbol_id -> {method_name: method_symbol_id}
        self.methods_of_class: dict[int, dict[str, int]] = {}
        # class simple name -> list[class_symbol_id]
        self.classes_by_name: dict[str, list[int]] = {}
        # type simple name -> list[symbol_id] for class|interface|enum (F2 lookups)
        self.types_by_name: dict[str, list[int]] = {}
        # supertype class/interface symbol_id -> list[subtype class symbol_id]
        # (F2: built from persisted implements/extends edges)
        self.subtypes_of: dict[int, list[int]] = {}
        self._load()

    def _load(self) -> None:
        # file_id -> language, so call/DI resolution can stay within one language
        # (a Java call must never link to a JS/view symbol of the same name).
        self.file_lang: dict[int, str] = {}
        for r in self.conn.execute("SELECT id, path, lang FROM files WHERE is_deleted=0"):
            self.path_to_file[r["path"]] = r["id"]
            self.file_to_path[r["id"]] = r["path"]
            self.file_lang[r["id"]] = r["lang"]
        rows = self.conn.execute(
            "SELECT id, file_id, name, kind, line_start, parent_id FROM symbols"
        ).fetchall()
        for r in rows:
            sid, fid, name, kind, ls = r["id"], r["file_id"], r["name"], r["kind"], r["line_start"]
            self.sym_meta[sid] = (fid, name, kind, ls)
            self.parent_of[sid] = r["parent_id"]
            self.local.setdefault((fid, name), sid)
            self.by_name.setdefault(name, []).append(sid)
            if kind in ("class", "struct"):
                self.classes_by_name.setdefault(name, []).append(sid)
            if kind in ("class", "struct", "interface", "trait", "enum", "module"):
                self.types_by_name.setdefault(name, []).append(sid)
        # second pass: build class -> methods once all symbols are known.
        # kinds that can own methods: class, struct, interface, trait, enum, module
        _owner_kinds = ("class", "struct", "interface", "trait", "enum", "module")
        for r in rows:
            pid = r["parent_id"]
            if pid is not None and pid in self.sym_meta and self.sym_meta[pid][2] in _owner_kinds:
                self.methods_of_class.setdefault(pid, {})[r["name"]] = r["id"]

        # F2: load persisted implements/extends edges -> subtypes_of map. These edges
        # are src=subtype class symbol, dst=supertype class/interface symbol. Missing
        # if this is the very first pass (inheritance emitted in the same run); the
        # full rebuild rebuilds the index between passes so the map is populated then.
        try:
            for e in self.conn.execute(
                "SELECT src_symbol_id, dst_symbol_id FROM edges "
                "WHERE kind IN ('implements','extends') "
                "AND src_symbol_id IS NOT NULL AND dst_symbol_id IS NOT NULL"
            ):
                self.subtypes_of.setdefault(e["dst_symbol_id"], []).append(e["src_symbol_id"])
        except sqlite3.OperationalError:
            pass

    def lang_of(self, symbol_id: int) -> str | None:
        """Language FAMILY of a symbol (via its file). JS/TS/view collapse to one
        family so legit js<->ts<->jsx resolution still works, while Java/C#/Python stay
        distinct (so a Java call can't resolve to a JS symbol)."""
        meta = self.sym_meta.get(symbol_id)
        if meta is None:
            return None
        return _lang_family(self.file_lang.get(meta[0]))

    # A method name declared on MORE than this many distinct supertype (interface/base)
    # owners is treated as "ubiquitous" (e.g. save/findById/findOne on dozens of
    # repositories). For those, name-only DI fanout would link a call to impls of every
    # unrelated interface, so we suppress it (the precise resolved-owner path still
    # applies when the call resolves to a specific interface method).
    _UBIQUITOUS_OWNER_THRESHOLD = 3

    def interface_method_impls(self, method_name: str, caller_lang: str | None = None
                               ) -> list[int]:
        """Impl-method ids for a method declared on interfaces/supertypes (F2), guarded.

        Guards against the ~35-way fan-out on ubiquitous names:
          - counts how many distinct supertype owners declare the name; if that exceeds
            the ubiquitous threshold, returns [] (too ambiguous to fan by name alone).
          - constrains results to the caller's language (no Java->JS leaps).
        """
        owners = [oid for oid in self.subtypes_of.keys()
                  if method_name in self.methods_of_class.get(oid, {})]
        if not owners or len(owners) > self._UBIQUITOUS_OWNER_THRESHOLD:
            return []
        out: list[int] = []
        seen: set[int] = set()
        for oid in owners:
            for m in self.impl_methods(oid, method_name):
                if m in seen:
                    continue
                if caller_lang is not None and not _langs_compatible(caller_lang, self.lang_of(m)):
                    continue
                seen.add(m)
                out.append(m)
        return out

    def impl_methods(self, owner_id: int, method_name: str) -> list[int]:
        """All same-named methods on concrete subtypes of the given class/interface (F2).

        Recursively walks subtypes (an interface may be implemented by an abstract base
        that concrete classes extend). Returns method symbol ids that exist on subtypes.
        """
        out: list[int] = []
        seen_owners: set[int] = set()
        stack = list(self.subtypes_of.get(owner_id, []))
        while stack:
            sub = stack.pop()
            if sub in seen_owners:
                continue
            seen_owners.add(sub)
            m = self.methods_of_class.get(sub, {}).get(method_name)
            if m is not None:
                out.append(m)
            stack.extend(self.subtypes_of.get(sub, []))
        return out

    def enclosing_class_id(self, symbol_id: int) -> int | None:
        """Walk up parents to the nearest enclosing class of a symbol."""
        cur = self.parent_of.get(symbol_id)
        seen: set[int] = set()
        while cur is not None and cur not in seen:
            seen.add(cur)
            if self.sym_meta.get(cur, (None, None, None, None))[2] == "class":
                return cur
            cur = self.parent_of.get(cur)
        return None

    def resolve_import_path(self, module: str, from_file: str) -> int | None:
        """Best-effort module string -> file_id (§5.3 import->path)."""
        if not module:
            return None

        # JS/TS relative import: "./util", "../a/b" (has a slash or starts with ./ or ../)
        if module.startswith(("./", "../")) or "/" in module:
            base = PurePosixPath(from_file).parent
            target = _normalize((base / module).as_posix())
            return self._match_file_candidates(target)

        # Python relative import: leading dots encode package levels.
        #   "."          -> current package
        #   ".mod"       -> sibling module `mod`
        #   "..config"   -> `config` one package up
        #   "...pkg.mod" -> `pkg/mod` two packages up
        if module.startswith("."):
            return self._resolve_python_relative(module, from_file)

        # Absolute dotted module: auth.tokens -> auth/tokens
        dotted = module.replace(".", "/")
        return self._match_file_candidates(dotted)

    def _resolve_python_relative(self, module: str, from_file: str) -> int | None:
        n_dots = len(module) - len(module.lstrip("."))
        remainder = module[n_dots:]  # e.g. "config", "pkg.mod", or "" for "." / ".."

        # The package of the importing file = its directory. Each extra dot beyond
        # the first climbs one more directory level.
        pkg_dir = PurePosixPath(from_file).parent
        levels_up = n_dots - 1
        for _ in range(levels_up):
            pkg_dir = pkg_dir.parent

        base = str(pkg_dir) if str(pkg_dir) != "." else ""
        sub = remainder.replace(".", "/") if remainder else ""
        if base and sub:
            target = f"{base}/{sub}"
        else:
            target = base or sub
        target = _normalize(target)
        return self._match_file_candidates(target)

    def _match_file_candidates(self, base_no_ext: str) -> int | None:
        base_no_ext = base_no_ext.strip("/")
        if not base_no_ext:
            return None
        candidates = [
            base_no_ext + ext
            for ext in (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "")
        ]
        candidates += [
            base_no_ext + "/__init__.py",
            base_no_ext + "/index.ts",
            base_no_ext + "/index.js",
            base_no_ext + "/index.tsx",
        ]
        for c in candidates:
            if c in self.path_to_file:
                return self.path_to_file[c]
        return None


def _normalize(path: str) -> str:
    parts: list[str] = []
    for seg in path.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    return "/".join(parts)


def extract_edges(
    *,
    conn: sqlite3.Connection,
    index: SymbolIndex,
    file_id: int,
    rel_path: str,
    parsed: ParsedFile,
    phase: str = "all",
) -> list[EdgeRow]:
    """Resolve a file's edges.

    phase (F2 two-pass support):
      'all'     — imports + inheritance + calls (+ DI fanout). Used by incremental sync
                  where the DB already carries prior inheritance for the fanout map.
      'inherit' — imports + inheritance edges ONLY. Pass 1 of a full rebuild.
      'calls'   — imports + calls (+ DI fanout) ONLY. Pass 2 of a full rebuild, run with
                  a SymbolIndex rebuilt after pass 1 so subtypes_of is populated.

    (imports are emitted in every phase because call resolution needs imported_names;
    duplicate import edges from a two-pass rebuild are deduped by the caller clearing
    edges between passes — see sync._rebuild_all_edges.)
    """
    do_inherit = phase in ("all", "inherit")
    do_calls = phase in ("all", "calls")
    edges: list[EdgeRow] = []

    # --- imports ---
    imported_names: dict[str, int] = {}  # imported symbol name -> dst_file_id
    emitted_dst: set[int | None] = set()

    # emit import edges once: in 'all' and 'inherit' phases (pass 1 of full rebuild).
    # In the 'calls' phase we still compute imported_names but don't re-emit edges.
    emit_import_edges = phase != "calls"

    def _emit_import(dst: int | None) -> None:
        if dst in emitted_dst:
            return
        emitted_dst.add(dst)
        if not emit_import_edges:
            return
        edges.append(
            EdgeRow(src_symbol_id=None, src_file_id=file_id,
                    dst_symbol_id=None, dst_file_id=dst, kind="imports")
        )

    for imp in parsed.imports:
        dst_file = index.resolve_import_path(imp.module, rel_path)
        _emit_import(dst_file)
        if dst_file is not None:
            for nm in imp.names:
                imported_names[nm] = dst_file

        # `from pkg import name` where name is itself a submodule: also resolve
        # pkg/name.py so submodule imports create a real file->file edge.
        for nm in imp.names:
            if nm in ("*",):
                continue
            submod = f"{imp.module}.{nm}" if imp.module else nm
            sub_file = index.resolve_import_path(submod, rel_path)
            if sub_file is not None and sub_file != dst_file:
                _emit_import(sub_file)
                imported_names[nm] = sub_file

    # --- inheritance (F2): implements / extends edges (subtype -> supertype) ---
    for inh in (getattr(parsed, "inherits", None) or []) if do_inherit else []:
        sub_ids = _first_type_in_file(index, file_id, inh.subtype)
        # subtype should be a class/interface declared in THIS file
        if sub_ids is None:
            sub_ids = index.local.get((file_id, inh.subtype))
        if sub_ids is None:
            continue
        for sup in inh.supertypes:
            dst = _resolve_type_symbol(index, file_id, imported_names, sup)
            edges.append(
                EdgeRow(
                    src_symbol_id=sub_ids,
                    src_file_id=file_id,
                    dst_symbol_id=dst,
                    dst_file_id=index.sym_meta[dst][0] if dst is not None else None,
                    kind=inh.kind,
                )
            )

    # --- calls ---
    # map enclosing symbol name -> src_symbol_id (local)
    for call in (parsed.calls if do_calls else []):
        src_sid = _local_symbol_id(index, file_id, call.enclosing_symbol)
        dst_sid, dst_file, kind = _resolve_call(index, file_id, imported_names, call, src_sid)
        edges.append(
            EdgeRow(
                src_symbol_id=src_sid,
                src_file_id=file_id,
                dst_symbol_id=dst_sid,
                dst_file_id=dst_file,
                kind=kind,
            )
        )
        # F2 DI fanout (SCOPE-ANCHORED + LANGUAGE-GATED): link the caller to concrete
        # implementations of the called method for the @Autowired / injected-interface
        # case. Crucially we only fan to impls of interfaces/types that are IN SCOPE at
        # the call site (same file or imported by it) — never every interface in the
        # repo that happens to declare the method name. This stops a generic call like
        # `save(...)` from fanning out to all ~35 *ServiceImpl.save in the codebase.
        # All targets are constrained to the CALLER'S LANGUAGE so a Java call can never
        # link to a JS/view symbol of the same name.
        simple_name = _call_simple_name(call)
        if simple_name:
            caller_lang = _lang_family(index.file_lang.get(file_id))
            fanned: set[int] = set()
            # (a) precise: the call already resolved to a supertype method -> its subtypes
            if dst_sid is not None:
                owner = index.parent_of.get(dst_sid)
                mname = index.sym_meta.get(dst_sid, (None, None, None, None))[1]
                if owner is not None and mname:
                    for impl_m in index.impl_methods(owner, mname):
                        fanned.add(impl_m)
            # (b) name-based DI fanout, GUARDED: only fires for methods declared on a
            #     small number of interfaces (not ubiquitous save/findById) and only
            #     within the caller's language. This is what fixes the ~35-way save
            #     fan-out and the cross-language leaves.
            for impl_m in index.interface_method_impls(simple_name, caller_lang=caller_lang):
                fanned.add(impl_m)
            for impl_m in fanned:
                if impl_m == dst_sid:
                    continue
                # language gate: never cross incompatible language boundaries on a fan
                if caller_lang is not None and not _langs_compatible(
                        caller_lang, index.lang_of(impl_m)):
                    continue
                edges.append(
                    EdgeRow(
                        src_symbol_id=src_sid,
                        src_file_id=file_id,
                        dst_symbol_id=impl_m,
                        dst_file_id=index.sym_meta[impl_m][0],
                        kind="calls",
                    )
                )
    return edges


def _call_simple_name(call: RawCall) -> str | None:
    text = (call.callee_text or "").strip()
    parts = [p for p in text.split("(")[0].split(".") if p]
    return parts[-1] if parts else None


def _is_trivial_accessor(name: str) -> bool:
    """True for a getter/setter-style accessor: setX / getX / isX (X starts uppercase).

    These are ubiquitous, high-collision, low-value call targets; a source-level match is
    frequently an unrelated class' accessor (the real one is framework-generated, e.g.
    Lombok), so linking a qualified accessor call to a lone global match is usually wrong.
    Plain `get()`/`set()`/`is()` with no property suffix are NOT treated as accessors.
    """
    for pre in ("set", "get", "is"):
        if name.startswith(pre) and len(name) > len(pre) and name[len(pre)].isupper():
            return True
    return False


def _first_type_in_file(index: SymbolIndex, file_id: int, name: str) -> int | None:
    for sid in index.types_by_name.get(name, []):
        if index.sym_meta.get(sid, (None,))[0] == file_id:
            return sid
    return None


def _resolve_type_symbol(index: SymbolIndex, file_id: int,
                         imported_names: dict[str, int], type_name: str) -> int | None:
    """Resolve a supertype simple name to a class/interface/enum symbol id.

    Order: same-file type -> imported name's file type -> unique global type.
    """
    # same file
    local = _first_type_in_file(index, file_id, type_name)
    if local is not None:
        return local
    # imported
    if type_name in imported_names:
        dst_file = imported_names[type_name]
        for sid in index.types_by_name.get(type_name, []):
            if index.sym_meta.get(sid, (None,))[0] == dst_file:
                return sid
    # unique global type of that name
    candidates = index.types_by_name.get(type_name, [])
    if len(candidates) == 1:
        return candidates[0]
    return None


def _lang_family(lang: str | None) -> str | None:
    """Collapse closely related languages into shared families for resolution.

    - javascript/typescript -> 'web'
    - c/cpp                 -> 'c_family' (lets .cpp resolve across .h/.hpp headers)
    - java/kotlin           -> 'jvm'      (lets mixed Java/Kotlin repos resolve)
    All other languages stay distinct so cross-language name collisions don't leak.
    'view' is left as-is and handled by _langs_compatible.
    """
    if lang in ("javascript", "typescript"):
        return "web"
    if lang in ("c", "cpp"):
        return "c_family"
    if lang in ("java", "kotlin"):
        return "jvm"
    return lang


def _langs_compatible(a: str | None, b: str | None) -> bool:
    """Whether a call in language family `a` may resolve to a symbol in family `b`.

    Same family always matches. A 'view' template (Razor/Vue/HTML) is allowed to call
    into either C# code-behind (Razor) or the web/JS family (Vue/HTML) — views are the
    one legitimately cross-language surface (their event handlers/actions target app
    code). Everything else requires an exact family match.
    """
    if a is None or b is None:
        return True  # unknown language -> don't block (avoid false negatives)
    if a == b:
        return True
    view_ok = {"view", "csharp", "web"}
    if a == "view" and b in view_ok:
        return True
    if b == "view" and a in view_ok:
        return True
    return False


def _local_symbol_id(index: SymbolIndex, file_id: int, name: str | None) -> int | None:
    if not name:
        return None
    return index.local.get((file_id, name))


@dataclass
class HttpRow:
    file_id: int
    symbol_id: int | None
    role: str
    verb: str
    raw_path: str
    norm_path: str
    line: int


def extract_http_rows(
    *,
    index: SymbolIndex,
    file_id: int,
    parsed: ParsedFile,
) -> list[HttpRow]:
    """Turn a file's harvested RawHttp entries into DB-ready rows (F1).

    Anchors each route/call to its enclosing symbol by name (same-file lookup), and
    computes the normalized path used for cross-side matching.
    """
    from .http_routes import normalize_path

    rows: list[HttpRow] = []
    for h in getattr(parsed, "https", None) or []:
        sid = _local_symbol_id(index, file_id, h.enclosing_symbol)
        rows.append(
            HttpRow(
                file_id=file_id,
                symbol_id=sid,
                role=h.role,
                verb=(h.verb or "ANY").upper(),
                raw_path=h.raw_path,
                norm_path=normalize_path(h.raw_path),
                line=h.line,
            )
        )
    return rows


def _resolve_call(
    index: SymbolIndex,
    file_id: int,
    imported_names: dict[str, int],
    call: RawCall,
    src_symbol_id: int | None,
) -> tuple[int | None, int | None, str]:
    """Scope-aware call resolution (§5.3, hardened).

    Resolution order:
      1. receiver-aware attribute calls:
         - `self.x` / `cls.x` -> method x of the enclosing class
         - `Klass.x` where Klass is a known class -> method x of that class
         - `imported.x` where imported maps to a file -> symbol x in that file
      2. bare local symbol in the same file
      3. imported name -> its source-file symbol
      4. global by-name fallback ONLY if unambiguous (exactly one match)
      5. otherwise -> unresolved edge (kind='references', dst NULL) — never guess
    """
    text = call.callee_text.strip()
    parts = [p for p in text.split("(")[0].split(".") if p]
    if not parts:
        return (None, None, "references")
    simple = parts[-1]
    receiver = parts[-2] if len(parts) >= 2 else None

    # 1. receiver-aware attribute calls
    if receiver is not None:
        if receiver in ("self", "cls"):
            cls_id = index.enclosing_class_id(src_symbol_id) if src_symbol_id else None
            if cls_id is not None:
                m = index.methods_of_class.get(cls_id, {}).get(simple)
                if m is not None:
                    return (m, index.sym_meta[m][0], "calls")
        # Klass.method — receiver is a known class name (unambiguous)
        cls_ids = index.classes_by_name.get(receiver)
        if cls_ids and len(cls_ids) == 1:
            m = index.methods_of_class.get(cls_ids[0], {}).get(simple)
            if m is not None:
                return (m, index.sym_meta[m][0], "calls")
        # imported_module.symbol — receiver maps to an imported file
        if receiver in imported_names:
            dst_file = imported_names[receiver]
            cand = index.local.get((dst_file, simple))
            if cand is not None:
                return (cand, dst_file, "calls")

    # 2. local symbol in same file
    sid = index.local.get((file_id, simple))
    if sid is not None:
        return (sid, index.sym_meta[sid][0], "calls")

    # 3. imported name -> its source file symbol
    if simple in imported_names:
        dst_file = imported_names[simple]
        cand = index.local.get((dst_file, simple))
        if cand is not None:
            return (cand, dst_file, "calls")
        return (None, dst_file, "calls")

    # 4. global by-name fallback ONLY when unambiguous — and only WITHIN the caller's
    #    language, so a Java call never resolves to a lone JS/TS/view symbol of the
    #    same name (cross-language name collision).
    #
    #    CRUCIALLY: only for UNQUALIFIED calls (no receiver), e.g. `helper()`. For a
    #    receiver-qualified call like `detailDTO.setCaseNo(...)` whose receiver type we
    #    could NOT resolve above, we must NOT attach to "the one global setCaseNo" — the
    #    receiver almost certainly isn't that class (this produced the misleading
    #    convertToPFDTO -> SpekarAuditCriteria.setCaseNo name-twin leaf). An unresolved
    #    qualified call is recorded as a reference, never a fabricated `calls` edge.
    matches = index.by_name.get(simple)
    if matches:
        caller_lang = _lang_family(index.file_lang.get(file_id))
        if caller_lang is not None:
            matches = [m for m in matches if _langs_compatible(caller_lang, index.lang_of(m))]
        if len(matches) == 1:
            # Exactly one candidate repo-wide: normally safe to link for both unqualified
            # (`helper()`) and qualified (`x.saveTrade()`) calls — there is no other
            # method it could mean. EXCEPT a receiver-qualified call to a trivial accessor
            # (setX/getX/isX): these are ubiquitous, and the real target is very often a
            # framework-generated accessor NOT present in the AST (e.g. Lombok @Data), so
            # the sole source-level match is usually an UNRELATED class' hand-written
            # accessor (the convertToPFDTO -> SpekarAuditCriteria.setCaseNo leaf). Don't
            # fabricate that low-value, likely-wrong edge; record a reference instead.
            best = matches[0]
            if receiver is not None and _is_trivial_accessor(simple):
                return (None, None, "references")
            return (best, index.sym_meta[best][0], "calls")

    # 5. ambiguous (multiple same-named candidates) or unknown -> reference edge, don't
    #    fabricate a target. This is what prevents a qualified call like
    #    `detailDTO.setCaseNo(...)` from being attached to an ARBITRARY one of many
    #    unrelated `setCaseNo` methods (the name-twin leaf) — with >1 candidates and an
    #    unresolved receiver type we cannot know which, so we don't guess.
    return (None, None, "references")
