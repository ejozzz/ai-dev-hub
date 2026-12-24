"""Tests for Interactive State Matrix."""

import pytest
from uiux_design_harness.state_matrix import capture_interaction_matrix


def test_capture_interaction_matrix_basic():
    html = """
    <div class="p-6 bg-slate-900">
        <button class="px-5 py-2.5 bg-indigo-600 text-white rounded-md text-sm font-medium hover:bg-indigo-500 active:scale-95 transition-all">
            Deploy Matrix
        </button>
    </div>
    """
    res = capture_interaction_matrix(
        html_content=html,
        target_selector="button",
        viewport_width=300,
        viewport_height=150,
    )
    assert res["success"] is True
    assert len(res["states_captured"]) == 5
    assert res["image_base64"].startswith("data:image/png;base64,")
    assert res["strip_width"] == 300 * 2 * 5  # device_scale_factor=2
