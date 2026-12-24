"""Tests for Micro-Motion & Spring Physics Studio."""

import pytest
from uiux_design_harness.motion_studio import generate_motion_system, SPRING_CURVES


def test_spring_curves_definitions():
    assert "snappy" in SPRING_CURVES
    assert "bouncy" in SPRING_CURVES
    assert "cubic-bezier" in SPRING_CURVES["snappy"]["bezier"]


def test_generate_motion_system():
    res = generate_motion_system()
    assert "curves" in res
    assert "css_stylesheet" in res
    assert ".motion-snappy" in res["css_stylesheet"]
    assert "@keyframes shimmer" in res["css_stylesheet"]
    assert "tailwind_config_snippet" in res
    assert "transitionTimingFunction" in res["tailwind_config_snippet"]
    assert "framer_motion_code" in res
