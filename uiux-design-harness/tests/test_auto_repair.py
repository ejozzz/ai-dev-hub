"""Tests for Autonomous Self-Healing Visual Repair Engine."""

import pytest
from uiux_design_harness.auto_repair import auto_repair_component


def test_auto_repair_touch_and_labels():
    # Flawed snippet: tiny button (< 44px), no aria-label, missing alt, small h1
    flawed_html = """
    <div class="bg-white text-black">
        <h1 style="font-size: 14px;">Tiny Header</h1>
        <button style="width: 20px; height: 20px;"><svg></svg></button>
        <img src="test.png">
    </div>
    """
    res = auto_repair_component(flawed_html, dark_mode=False)
    assert res["success"] is True
    assert res["repairs_applied_count"] >= 3
    repaired = res["repaired_code"]
    assert "min-h-[44px]" in repaired
    assert "aria-label=" in repaired
    assert "alt=" in repaired
