"""Tests for Aesthetic Engine (Archetypes, Modular Scale, Color Harmonies)."""

import pytest
from uiux_design_harness.aesthetic_engine import (
    build_design_system,
    generate_color_harmonies,
    contrast_ratio,
    relative_luminance,
    hex_to_rgb,
    rgb_to_hex,
    DesignArchetype,
    TypeScaleRatio,
)


def test_hex_rgb_conversions():
    assert hex_to_rgb("#ffffff") == (255, 255, 255)
    assert hex_to_rgb("#000000") == (0, 0, 0)
    assert hex_to_rgb("#6366f1") == (99, 102, 241)
    assert rgb_to_hex(99, 102, 241) == "#6366f1"


def test_contrast_ratio():
    # Pure white vs pure black should be ~21.0:1
    ratio = contrast_ratio("#ffffff", "#000000")
    assert pytest.approx(ratio, 0.1) == 21.0

    # Same color should be 1.0:1
    assert pytest.approx(contrast_ratio("#ffffff", "#ffffff"), 0.01) == 1.0


def test_color_harmonies():
    harmonies = generate_color_harmonies("#6366f1")
    assert "complementary" in harmonies
    assert "triadic_1" in harmonies
    assert "analogous_1" in harmonies
    assert harmonies["seed"] == "#6366f1"


def test_build_design_system_archetypes():
    for arch in DesignArchetype:
        ds = build_design_system(archetype=arch.value)
        assert ds.archetype == arch.value
        assert ds.colors.background.startswith("#") or ds.colors.background.startswith("rgba")
        assert ds.typography.h1.font_size.endswith("px")
        assert ds.typography.body.font_size == "16px"
        assert ds.radius.md
        assert ds.shadows.sm


def test_custom_seed_color_palette():
    ds = build_design_system(
        archetype=DesignArchetype.OBSIDIAN_LINEAR.value,
        primary_seed_color="#06b6d4",
    )
    assert ds.colors.primary == "#06b6d4"
