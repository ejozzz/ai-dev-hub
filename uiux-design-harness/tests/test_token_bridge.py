"""Tests for Token Bridge transpilation."""

import json
from uiux_design_harness.aesthetic_engine import build_design_system, DesignArchetype
from uiux_design_harness.token_bridge import (
    tokens_to_tailwind,
    tokens_to_css,
    tokens_to_flutter,
    tokens_to_w3c_json,
    transpile_tokens,
)


def test_tokens_to_tailwind():
    ds = build_design_system(archetype=DesignArchetype.OBSIDIAN_LINEAR.value)
    tw = tokens_to_tailwind(ds)
    assert "module.exports" in tw
    assert "theme" in tw
    assert ds.colors.background in tw


def test_tokens_to_css():
    ds = build_design_system(archetype=DesignArchetype.WARM_EDITORIAL.value)
    css = tokens_to_css(ds)
    assert ":root" in css
    assert "--color-bg:" in css
    assert "--font-serif:" in css


def test_tokens_to_flutter():
    ds = build_design_system(archetype=DesignArchetype.NEO_BRUTALIST.value)
    dart = tokens_to_flutter(ds)
    assert "ThemeData" in dart
    assert "ColorScheme" in dart
    assert "0xFF" in dart


def test_tokens_to_w3c_json():
    ds = build_design_system(archetype=DesignArchetype.GLASS_BENTO.value)
    w3c = tokens_to_w3c_json(ds)
    parsed = json.loads(w3c)
    assert "$schema" in parsed
    assert "$value" in parsed["color"]["background"]


def test_transpile_all():
    ds = build_design_system(archetype=DesignArchetype.CYBER_INDUSTRIAL.value)
    all_formats = transpile_tokens(ds, target_format="all")
    assert "tailwind" in all_formats
    assert "css" in all_formats
    assert "flutter" in all_formats
    assert "w3c_json" in all_formats
