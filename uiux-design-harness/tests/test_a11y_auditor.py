"""Tests for UX & Accessibility (a11y) Auditor."""

import pytest
from uiux_design_harness.a11y_auditor import audit_component_ux


def test_audit_detects_small_touch_targets():
    html = """
    <div class="p-4 bg-white text-black">
        <button style="width: 20px; height: 20px; font-size: 10px;">x</button>
    </div>
    """
    report = audit_component_ux(html, dark_mode=False)
    assert report.critical_count > 0 or report.warning_count > 0
    categories = [i.category for i in report.issues]
    assert "touch_target" in categories


def test_audit_clean_component():
    html = """
    <div class="p-6 bg-slate-900 text-white min-h-[100px]">
        <h1 class="text-xl font-bold text-white mb-4">Accessible Header</h1>
        <p class="text-slate-200 text-base mb-4">High contrast legible body text.</p>
        <button class="px-6 py-3 bg-indigo-600 text-white rounded min-w-[120px] min-h-[44px] font-semibold text-sm">
            Accessible Button
        </button>
    </div>
    """
    report = audit_component_ux(html, dark_mode=True)
    assert report.score >= 80
