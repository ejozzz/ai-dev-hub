"""Tests for Procedural Textures & Micro-Craft."""

import pytest
from uiux_design_harness.textures import (
    generate_svg_noise_data_uri,
    generate_mesh_gradient_css,
    generate_procedural_textures,
)


def test_svg_noise_data_uri():
    uri = generate_svg_noise_data_uri(opacity=0.05)
    assert uri.startswith("data:image/svg+xml;base64,")


def test_mesh_gradient_css():
    css_dark = generate_mesh_gradient_css("#6366f1", "#38bdf8", "#0f1012", "#08090a", mode="dark")
    assert "radial-gradient" in css_dark
    assert "#6366f1" in css_dark

    css_light = generate_mesh_gradient_css("#2563eb", "#06b6d4", "#ffffff", "#f8fafc", mode="light")
    assert "radial-gradient" in css_light


def test_generate_procedural_textures():
    textures = generate_procedural_textures(mode="dark")
    assert "noise_data_uri" in textures
    assert "mesh_css" in textures
    assert "rim_light_css" in textures
    assert "corner_bracket_css" in textures
