"""Tests for Parametric Vibe Synthesizer."""

import pytest
from uiux_design_harness.vibe_synthesizer import synthesize_vibe, blend_archetypes, interpolate_hex_colors


def test_interpolate_hex_colors():
    # 50% between black and white should be ~#808080
    mid = interpolate_hex_colors("#000000", "#ffffff", 0.5)
    assert mid == "#808080"


def test_synthesize_vibe_semantic_match():
    braun = synthesize_vibe("Dieter Rams Braun Hi-Fi Audio")
    assert braun.mode == "light"
    assert "Inter" in braun.typography.font_family_sans
    assert braun.colors.primary == "#d9531e"


def test_synthesize_vibe_dynamic_mood():
    biotech = synthesize_vibe("Bioluminescent Deep Sea Biotech Dashboard")
    assert biotech.mode == "dark"
    assert biotech.colors.primary.startswith("#")


def test_blend_archetypes():
    hybrid = blend_archetypes(
        {"warm_editorial": 0.7, "cyber_industrial": 0.3},
        name="Editorial Telemetry",
    )
    assert hybrid.name == "Editorial Telemetry"
    assert hybrid.colors.background.startswith("#")
    assert hybrid.typography.h1.font_size
