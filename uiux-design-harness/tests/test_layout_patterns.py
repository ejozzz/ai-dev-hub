"""Tests for Compositional Layout Patterns."""

import pytest
from uiux_design_harness.layout_patterns import get_layout_pattern, list_layout_patterns


def test_list_layout_patterns():
    patterns = list_layout_patterns()
    assert len(patterns) >= 4
    ids = [p["id"] for p in patterns]
    assert "asymmetric_bento" in ids
    assert "editorial_split" in ids
    assert "telemetry_hud" in ids
    assert "floating_dock" in ids


def test_get_layout_pattern():
    bento = get_layout_pattern("asymmetric_bento")
    assert "markup" in bento
    assert "grid" in bento["markup"]
    assert "md:col-span-8" in bento["markup"]
