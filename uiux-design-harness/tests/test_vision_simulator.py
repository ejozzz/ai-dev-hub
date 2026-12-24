"""Tests for Vision Deficiency & Colorblind Simulator."""

import pytest
from uiux_design_harness.vision_simulator import simulate_color_deficiencies


def test_simulate_color_deficiencies():
    html = """
    <div class="p-6 bg-slate-900 text-white">
        <span class="px-2 py-1 bg-red-600 text-white rounded text-xs">Error</span>
        <span class="px-2 py-1 bg-emerald-600 text-white rounded text-xs ml-2">Success</span>
    </div>
    """
    res = simulate_color_deficiencies(
        html_content=html,
        viewport_width=300,
        viewport_height=200,
    )
    assert res["success"] is True
    assert len(res["conditions_tested"]) == 4
    assert res["image_base64"].startswith("data:image/png;base64,")
