"""Tests for MCP Server tool invocations."""

import pytest
from uiux_design_harness.server import (
    uiux_list_archetypes,
    uiux_generate_design_system,
    uiux_export_tokens,
    uiux_render_preview,
    uiux_stress_test,
    uiux_audit_accessibility,
)


def test_server_list_archetypes():
    res = uiux_list_archetypes()
    assert res["count"] >= 6
    assert "obsidian_linear" in res["archetypes"]
    assert "warm_editorial" in res["archetypes"]


def test_server_generate_and_export():
    sys = uiux_generate_design_system(archetype="neo_brutalist")
    assert sys["archetype"] == "neo_brutalist"

    exported = uiux_export_tokens(tokens=sys, format="tailwind")
    assert exported["format"] == "tailwind"
    assert "module.exports" in exported["content"]


def test_server_render_preview():
    html = "<div class='p-4 bg-black text-white'><h1>Test</h1></div>"
    res = uiux_render_preview(html_content=html, viewport_width=600, viewport_height=400)
    assert res["success"] is True
    assert res["image_base64"].startswith("data:image/png;base64,")


def test_server_stress_test():
    html = "<div class='p-4 bg-black text-white'><h2>Title</h2></div>"
    res = uiux_stress_test(html_content=html, scenario="overflow")
    assert res["scenarios_count"] >= 1


def test_server_audit():
    html = "<div class='p-4 bg-white text-black'><button class='p-4 min-h-[44px] min-w-[44px]'>Submit</button></div>"
    res = uiux_audit_accessibility(html_content=html)
    assert "score" in res
    assert res["score"] > 0
