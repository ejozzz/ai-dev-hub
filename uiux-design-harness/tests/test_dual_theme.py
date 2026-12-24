"""Tests for Dual-Theme Split-Screen Canvas."""

import pytest
from uiux_design_harness.dual_theme import render_theme_duo


def test_render_theme_duo():
    html = """
    <div class="p-6 bg-surface border border-border rounded-xl shadow-lg">
        <h3 class="text-xl font-bold text-text-primary">Theme Parity Card</h3>
        <p class="text-sm text-text-secondary mt-2">Checking contrast consistency across dark and light.</p>
        <button class="mt-4 px-4 py-2 bg-primary text-primary-fg rounded text-sm font-medium">Verify</button>
    </div>
    """
    res = render_theme_duo(
        html_content=html,
        viewport_width=400,
        viewport_height=300,
    )
    assert res["success"] is True
    assert res["image_base64"].startswith("data:image/png;base64,")
    assert res["canvas_width"] == 400 * 2 * 2  # device_scale_factor=2, 2 frames side-by-side
