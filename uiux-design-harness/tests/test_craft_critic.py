"""Tests for Visual Craft & Design Heuristic Critic."""

import pytest
from uiux_design_harness.craft_critic import critique_visual_craft


def test_craft_critic_high_contrast_hierarchy():
    html = """
    <div class="max-w-4xl p-8 bg-slate-900 text-white space-y-4">
        <h1 class="text-5xl font-bold tracking-tight">Monumental Header</h1>
        <p class="text-base text-slate-300 leading-relaxed">Readable body text with proper dynamic hierarchy.</p>
        <button class="px-6 py-3 bg-indigo-600 rounded text-sm font-semibold">Action</button>
    </div>
    """
    res = critique_visual_craft(html, dark_mode=True)
    assert res["success"] is True
    assert res["craft_score"] >= 75
    assert res["typographic_ratio"] >= 2.0
    assert "grade" in res


def test_craft_critic_flags_weak_hierarchy():
    # H1 is 18px and body is 16px -> weak ratio
    html = """
    <div class="p-4 bg-white text-black">
        <h1 style="font-size: 18px;">Weak Title</h1>
        <p style="font-size: 16px;">Body text is almost the same size as title.</p>
    </div>
    """
    res = critique_visual_craft(html, dark_mode=False)
    assert res["success"] is True
    dimensions = [f["dimension"] for f in res["feedback"]]
    assert "typography_hierarchy" in dimensions
