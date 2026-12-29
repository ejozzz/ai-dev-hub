"""Tests for Go, Rust, Kotlin, PHP, Ruby, C/C++, Dart, and SQL parsers & indexing."""

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.graph.entity_graph import _determine_category
from code_context.indexing import sync
from code_context.parsers.registry import lang_for_path, parser_for_path


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("main.go", "go"),
        ("lib.rs", "rust"),
        ("App.kt", "kotlin"),
        ("build.gradle.kts", "kotlin"),
        ("index.php", "php"),
        ("service.rb", "ruby"),
        ("tasks.rake", "ruby"),
        ("app.gemspec", "ruby"),
        ("util.c", "c"),
        ("util.h", "c"),
        ("service.cpp", "cpp"),
        ("service.cc", "cpp"),
        ("service.cxx", "cpp"),
        ("service.hpp", "cpp"),
        ("service.hh", "cpp"),
        ("service.hxx", "cpp"),
        ("widget.dart", "dart"),
        ("schema.sql", "sql"),
    ],
)
def test_extra_language_detection(filename, expected):
    assert lang_for_path(filename) == expected
    assert parser_for_path(filename) is not None


def test_go_parser():
    src = (
        b'package svc\n'
        b'import (\n'
        b'    "fmt"\n'
        b'    h "net/http"\n'
        b')\n'
        b'type Base struct{}\n'
        b'type Service struct {\n'
        b'    Base\n'
        b'    name string\n'
        b'}\n'
        b'type Runner interface {\n'
        b'    Base\n'
        b'    Run() error\n'
        b'}\n'
        b'// New creates a service\n'
        b'func New(n string) *Service { return &Service{name: n} }\n'
        b'func (s *Service) Run() error { fmt.Println(s.name); return nil }\n'
    )
    pf = parser_for_path("service.go").parse_file("service.go", src)
    assert pf.error_ratio == 0.0
    by_name = {s.name: s for s in pf.symbols}
    assert by_name["Base"].kind == "struct"
    assert by_name["Service"].kind == "struct"
    assert by_name["Runner"].kind == "interface"
    assert by_name["New"].kind == "function"
    assert by_name["New"].docstring == "New creates a service"
    assert by_name["Run"].kind == "method"
    assert by_name["Run"].parent == "Service"

    mods = {i.module: i.names for i in pf.imports}
    assert mods["fmt"] == ["fmt"]
    assert mods["net/http"] == ["h"]
    assert "fmt.Println" in {c.callee_text for c in pf.calls}
    assert any(inh.subtype == "Service" and "Base" in inh.supertypes for inh in pf.inherits)
    assert any(inh.subtype == "Runner" and "Base" in inh.supertypes for inh in pf.inherits)


def test_rust_parser():
    src = (
        b"use std::collections::HashMap;\n"
        b"use crate::auth::{Token, verify};\n"
        b"pub mod inner { pub fn helper() {} }\n"
        b"/// Runs tasks\n"
        b"pub trait Runner { fn run(&self); }\n"
        b"pub struct Svc { name: String }\n"
        b"pub enum Status { Ok, Err }\n"
        b"pub type Alias = HashMap<String, i32>;\n"
        b"impl Runner for Svc {\n"
        b"    fn run(&self) { verify(&self.name); }\n"
        b"}\n"
        b"impl Svc {\n"
        b"    pub fn new(n: String) -> Self { Self { name: n } }\n"
        b"}\n"
        b"macro_rules! mk { () => {} }\n"
    )
    pf = parser_for_path("lib.rs").parse_file("lib.rs", src)
    assert pf.error_ratio == 0.0
    by_name = {(s.name, s.parent): s for s in pf.symbols}
    assert by_name[("inner", None)].kind == "module"
    assert by_name[("Runner", None)].kind == "trait"
    assert by_name[("Runner", None)].docstring == "Runs tasks"
    assert by_name[("Svc", None)].kind == "struct"
    assert by_name[("Status", None)].kind == "enum"
    assert by_name[("Alias", None)].kind == "type"
    assert by_name[("mk", None)].kind == "macro"
    assert by_name[("run", "Svc")].kind == "method"
    assert by_name[("new", "Svc")].kind == "method"
    assert by_name[("helper", "inner")].kind == "function"

    mods = {i.module: i.names for i in pf.imports}
    assert mods["std::collections"] == ["HashMap"]
    assert set(mods["crate::auth"]) == {"Token", "verify"}
    assert "verify" in {c.callee_text for c in pf.calls}
    assert any(
        inh.subtype == "Svc" and inh.supertypes == ["Runner"] and inh.kind == "implements"
        for inh in pf.inherits
    )


def test_kotlin_parser():
    src = (
        b"package com.app\n"
        b"import com.app.Token\n"
        b"interface Base {\n"
        b"    fun run()\n"
        b"}\n"
        b"enum class Status { OK, ERR }\n"
        b"class Svc(val n: String) : Base {\n"
        b'    constructor() : this("d")\n'
        b"    override fun run() { helper(n) }\n"
        b"}\n"
        b"object Singleton {\n"
        b"    fun get(): Svc = Svc()\n"
        b"}\n"
        b"typealias StrMap = Map<String, String>\n"
        b"fun helper(x: String) = println(x)\n"
    )
    pf = parser_for_path("Svc.kt").parse_file("Svc.kt", src)
    assert pf.error_ratio == 0.0
    by_name = {(s.name, s.parent): s for s in pf.symbols}
    assert by_name[("Base", None)].kind == "interface"
    assert by_name[("Status", None)].kind == "enum"
    assert by_name[("Svc", None)].kind == "class"
    assert by_name[("constructor", "Svc")].kind == "method"
    assert by_name[("run", "Svc")].kind == "method"
    assert by_name[("Singleton", None)].kind == "class"
    assert by_name[("get", "Singleton")].kind == "method"
    assert by_name[("StrMap", None)].kind == "type"
    assert by_name[("helper", None)].kind == "function"

    assert any(i.module == "com.app" and i.names == ["Token"] for i in pf.imports)
    assert "helper" in {c.callee_text for c in pf.calls}
    assert any(inh.subtype == "Svc" and "Base" in inh.supertypes for inh in pf.inherits)


def test_php_parser():
    src = (
        b"<?php\n"
        b"namespace App\\Auth;\n"
        b"use App\\Core\\Token;\n"
        b"use App\\Core\\{Logger, Config};\n"
        b"trait Loggable { public function log() {} }\n"
        b"interface Runner { public function run(); }\n"
        b"enum Status { case Ok; }\n"
        b"class Svc extends Base implements Runner {\n"
        b"    use Loggable;\n"
        b"    public function run() {\n"
        b"        $this->log();\n"
        b"        $t = new Token();\n"
        b"        helper();\n"
        b"        Foo::bar();\n"
        b"    }\n"
        b"}\n"
        b"function helper() {}\n"
    )
    pf = parser_for_path("Svc.php").parse_file("Svc.php", src)
    assert pf.error_ratio == 0.0
    by_name = {(s.name, s.parent): s for s in pf.symbols}
    assert by_name[("Loggable", None)].kind == "trait"
    assert by_name[("Runner", None)].kind == "interface"
    assert by_name[("Status", None)].kind == "enum"
    assert by_name[("Svc", None)].kind == "class"
    assert by_name[("run", "Svc")].kind == "method"
    assert by_name[("helper", None)].kind == "function"

    mods = {i.module: i.names for i in pf.imports}
    assert "Token" in mods["App\\Core"] or any(i.names == ["Token"] for i in pf.imports)
    assert any(set(i.names) == {"Logger", "Config"} for i in pf.imports)
    callees = {c.callee_text for c in pf.calls}
    assert {"helper", "Token", "Foo::bar", "$this.log"} <= callees
    assert any(inh.subtype == "Svc" and inh.supertypes == ["Base"] and inh.kind == "extends" for inh in pf.inherits)
    assert any(inh.subtype == "Svc" and "Runner" in inh.supertypes and inh.kind == "implements" for inh in pf.inherits)
    assert any(inh.subtype == "Svc" and "Loggable" in inh.supertypes and inh.kind == "implements" for inh in pf.inherits)


def test_ruby_parser():
    src = (
        b'require "json"\n'
        b'require_relative "./helper"\n'
        b"module Auth\n"
        b"  module Mixin; end\n"
        b"  class Svc < Base\n"
        b"    include Mixin\n"
        b"    def self.build; new; end\n"
        b"    def run(x)\n"
        b"      helper(x)\n"
        b"    end\n"
        b"  end\n"
        b"end\n"
        b"def top_fn; end\n"
    )
    pf = parser_for_path("svc.rb").parse_file("svc.rb", src)
    assert pf.error_ratio == 0.0
    by_name = {(s.name, s.parent): s for s in pf.symbols}
    assert by_name[("Auth", None)].kind == "module"
    assert by_name[("Mixin", "Auth")].kind == "module"
    assert by_name[("Svc", "Auth")].kind == "class"
    assert by_name[("build", "Svc")].kind == "method"
    assert by_name[("run", "Svc")].kind == "method"
    assert by_name[("top_fn", None)].kind == "function"

    imp_mods = {i.module for i in pf.imports}
    assert {"json", "./helper"} <= imp_mods
    assert "helper" in {c.callee_text for c in pf.calls}
    assert any(inh.subtype == "Svc" and inh.supertypes == ["Base"] and inh.kind == "extends" for inh in pf.inherits)
    assert any(inh.subtype == "Svc" and inh.supertypes == ["Mixin"] and inh.kind == "implements" for inh in pf.inherits)


def test_c_and_cpp_parser():
    c_src = (
        b'#include <stdio.h>\n'
        b'#include "auth.h"\n'
        b'#define MAX(a,b) ((a)>(b)?(a):(b))\n'
        b'struct User { int id; };\n'
        b'enum State { OK, ERR };\n'
        b'typedef int MyInt;\n'
        b'int helper(int x);\n'
        b'int* make(int x) { helper(x); return 0; }\n'
    )
    cpf = parser_for_path("auth.c").parse_file("auth.c", c_src)
    assert cpf.error_ratio == 0.0
    c_names = {s.name: s for s in cpf.symbols}
    assert c_names["MAX"].kind == "macro"
    assert c_names["User"].kind == "struct"
    assert c_names["State"].kind == "enum"
    assert c_names["MyInt"].kind == "type"
    assert c_names["helper"].kind == "function"
    assert c_names["make"].kind == "function"
    assert {"stdio.h", "auth.h"} <= {i.module for i in cpf.imports}
    assert "helper" in {c.callee_text for c in cpf.calls}

    cpp_src = (
        b"#include <vector>\n"
        b"namespace app {\n"
        b"class Base {};\n"
        b"class Svc : public Base {\n"
        b"public:\n"
        b"    void run();\n"
        b"};\n"
        b"void Svc::run() { helper(); }\n"
        b"struct Pair { int a; };\n"
        b"}\n"
    )
    cpp_pf = parser_for_path("svc.cpp").parse_file("svc.cpp", cpp_src)
    assert cpp_pf.error_ratio == 0.0
    by_name = {(s.name, s.parent): s for s in cpp_pf.symbols}
    assert by_name[("app", None)].kind == "module"
    assert by_name[("Base", "app")].kind == "class"
    assert by_name[("Svc", "app")].kind == "class"
    assert by_name[("Pair", "app")].kind == "struct"
    assert by_name[("run", "Svc")].kind == "method"
    assert "helper" in {c.callee_text for c in cpp_pf.calls}
    assert any(inh.subtype == "Svc" and inh.supertypes == ["Base"] for inh in cpp_pf.inherits)


def test_dart_parser():
    src = (
        b"import 'dart:async';\n"
        b"import 'package:app/token.dart';\n"
        b"mixin LogMixin {}\n"
        b"enum Status { ok, err }\n"
        b"class Svc extends Base with LogMixin implements Runner {\n"
        b"  Svc();\n"
        b"  String get name => 'x';\n"
        b"  void run() { helper(); this.other(1); }\n"
        b"}\n"
        b"extension SvcExt on Svc { void ext() {} }\n"
        b"typedef Handler = void Function(String);\n"
        b"void helper() {}\n"
    )
    pf = parser_for_path("svc.dart").parse_file("svc.dart", src)
    assert pf.error_ratio == 0.0
    by_name = {(s.name, s.parent): s for s in pf.symbols}
    assert by_name[("LogMixin", None)].kind == "class"
    assert by_name[("Status", None)].kind == "enum"
    assert by_name[("Svc", None)].kind == "class"
    assert by_name[("Svc", "Svc")].kind == "method"
    assert by_name[("name", "Svc")].kind == "method"
    assert by_name[("run", "Svc")].kind == "method"
    assert by_name[("SvcExt", None)].kind == "class"
    assert by_name[("ext", "SvcExt")].kind == "method"
    assert by_name[("Handler", None)].kind == "type"
    assert by_name[("helper", None)].kind == "function"

    imp_mods = {i.module for i in pf.imports}
    assert {"dart:async", "package:app/token.dart"} <= imp_mods
    callees = {c.callee_text for c in pf.calls}
    assert "helper" in callees
    assert "this.other" in callees
    assert any(inh.subtype == "Svc" and "Base" in inh.supertypes and inh.kind == "extends" for inh in pf.inherits)
    assert any(inh.subtype == "Svc" and "LogMixin" in inh.supertypes and inh.kind == "implements" for inh in pf.inherits)
    assert any(inh.subtype == "Svc" and "Runner" in inh.supertypes and inh.kind == "implements" for inh in pf.inherits)


def test_sql_parser_and_entity_category():
    src = (
        b"-- create orders schema\n"
        b"CREATE TABLE app.orders (\n"
        b"  id INT PRIMARY KEY,\n"
        b"  user_id INT REFERENCES app.users(id)\n"
        b");\n"
        b"/* summary view */\n"
        b"CREATE OR REPLACE VIEW app.v_orders AS\n"
        b"  SELECT * FROM app.orders JOIN app.users ON app.orders.user_id = app.users.id;\n"
        b"CREATE OR REPLACE PROCEDURE app.sync_orders AS\n"
        b"BEGIN\n"
        b"  CALL app.refresh_cache();\n"
        b"END;\n"
        b"/\n"
        b"CREATE OR REPLACE FUNCTION app.calc_total() RETURNS INT AS $$\n"
        b"BEGIN RETURN 1; END;\n"
        b"$$;\n"
        b"CREATE OR REPLACE PACKAGE app.order_pkg AS END order_pkg;\n"
        b"CREATE TRIGGER app.trg_orders AFTER INSERT ON app.orders BEGIN SELECT 1; END;\n"
        b"CREATE UNIQUE INDEX app.idx_orders_user ON app.orders(user_id);\n"
    )
    pf = parser_for_path("schema.sql").parse_file("schema.sql", src)
    assert pf.error_ratio == 0.0
    by_name = {s.name: s for s in pf.symbols}
    assert by_name["orders"].kind == "table"
    assert by_name["v_orders"].kind == "view"
    assert by_name["sync_orders"].kind == "procedure"
    assert by_name["calc_total"].kind == "function"
    assert by_name["order_pkg"].kind == "module"
    assert by_name["trg_orders"].kind == "trigger"
    assert by_name["idx_orders_user"].kind == "index"

    callees = {c.callee_text for c in pf.calls}
    assert {"users", "orders", "refresh_cache"} <= callees

    # Ensure SQL views classify as database, NEVER ui
    assert _determine_category("view", "db/schema.sql", "sql") == "database"
    assert _determine_category("view", "schema.sql", "sql") == "database"
    assert _determine_category("table", "schema.sql", "sql") == "database"
    assert _determine_category("procedure", "schema.sql", "sql") == "database"
    assert _determine_category("trigger", "schema.sql", "sql") == "database"
    assert _determine_category("index", "schema.sql", "sql") == "database"
    assert _determine_category("view", "Views/Home.cshtml", "view") == "ui"


def test_multilang_repo_end_to_end_indexing_and_families(tmp_path):
    repo = tmp_path / "polyglot"
    repo.mkdir()
    (repo / "main.go").write_text("package main\nfunc GoHelper() {}\nfunc RunGo() { GoHelper() }\n")
    (repo / "lib.rs").write_text("pub fn rust_helper() {}\npub fn run_rust() { rust_helper(); }\n")
    (repo / "JavaBase.java").write_text("public class JavaBase { public void baseCall() {} }\n")
    (repo / "Child.kt").write_text(
        "class Child : JavaBase() { fun runKt() { baseCall() } }\n"
    )
    (repo / "index.php").write_text("<?php\nfunction php_helper() {}\nfunction php_main() { php_helper(); }\n")
    (repo / "app.rb").write_text("def rb_helper; end\ndef rb_main; rb_helper(); end\n")
    (repo / "math.h").write_text("int add_nums(int a, int b);\n")
    (repo / "calc.cpp").write_text('#include "math.h"\nint compute() { return add_nums(1, 2); }\n')
    (repo / "app.dart").write_text("void dartHelper() {}\nvoid dartMain() { dartHelper(); }\n")
    (repo / "init.sql").write_text("CREATE TABLE users (id INT);\nCREATE VIEW v_users AS SELECT * FROM users;\n")

    sync.full_index(Config(), repo)
    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    langs = {r["path"]: r["lang"] for r in conn.execute("SELECT path, lang FROM files WHERE is_deleted=0")}
    assert langs == {
        "main.go": "go",
        "lib.rs": "rust",
        "JavaBase.java": "java",
        "Child.kt": "kotlin",
        "index.php": "php",
        "app.rb": "ruby",
        "math.h": "c",
        "calc.cpp": "cpp",
        "app.dart": "dart",
        "init.sql": "sql",
    }

    # Verify cross-family edges: cpp -> h (c_family) and kt -> java (jvm)
    call_edges = {
        (r["src"], r["dst"])
        for r in conn.execute(
            "SELECT s1.name AS src, s2.name AS dst FROM edges e "
            "JOIN symbols s1 ON s1.id = e.src_symbol_id "
            "JOIN symbols s2 ON s2.id = e.dst_symbol_id "
            "WHERE e.kind = 'calls'"
        )
    }
    assert ("compute", "add_nums") in call_edges
    assert ("runKt", "baseCall") in call_edges
    assert ("RunGo", "GoHelper") in call_edges
    assert ("run_rust", "rust_helper") in call_edges
    assert ("php_main", "php_helper") in call_edges
    assert ("rb_main", "rb_helper") in call_edges
    assert ("dartMain", "dartHelper") in call_edges
    assert ("v_users", "users") in call_edges

    inherit_edges = {
        (r["src"], r["dst"])
        for r in conn.execute(
            "SELECT s1.name AS src, s2.name AS dst FROM edges e "
            "JOIN symbols s1 ON s1.id = e.src_symbol_id "
            "JOIN symbols s2 ON s2.id = e.dst_symbol_id "
            "WHERE e.kind IN ('extends', 'implements')"
        )
    }
    assert ("Child", "JavaBase") in inherit_edges
    conn.close()
