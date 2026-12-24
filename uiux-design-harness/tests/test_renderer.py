"""Tests for Headless Playwright Renderer."""

import pytest
from uiux_design_harness.renderer import capture_preview
from uiux_design_harness.aesthetic_engine import build_design_system, DesignArchetype


def test_capture_preview_basic():
    html = """
    <div class="p-6 bg-slate-900 border border-slate-800 rounded-lg text-white">
        <h1 class="text-xl font-bold">Preview Test Card</h1>
        <p class="text-sm text-slate-400 mt-2">Testing the visual feedback rendering harness.</p>
        <button class="mt-4 px-4 py-2 bg-indigo-600 rounded text-sm font-medium">Click me</button>
    </div>
    """
    tokens = build_design_system(archetype=DesignArchetype.OBSIDIAN_LINEAR.value)
    result = capture_preview(
        html_content=html,
        tokens=tokens,
        viewport_width=800,
        viewport_height=600,
        dark_mode=True,
    )
    assert result.success is True
    assert result.viewport_width == 800
    assert result.image_base64 is not None
    assert result.image_base64.startswith("data:image/png;base64,")
    assert result.has_horizontal_overflow is False
