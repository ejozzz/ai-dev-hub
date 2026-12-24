"""Tests for Chaos Stress Tester."""

import pytest
from uiux_design_harness.stress_tester import inject_extreme_text, inject_empty_state, run_stress_suite
from uiux_design_harness.aesthetic_engine import build_design_system, DesignArchetype


def test_inject_extreme_text():
    sample = "<p>John Doe</p>"
    injected = inject_extreme_text(sample)
    assert "Bartholomew-Maximilian" in injected


def test_inject_empty_state():
    sample = "<table><tbody><tr><td>Row 1</td></tr></tbody></table>"
    injected = inject_empty_state(sample)
    assert "No records found" in injected


def test_run_stress_suite():
    html = """
    <div class="w-full p-4 bg-slate-900 text-white rounded">
        <h2>Card Title</h2>
        <p>Short content.</p>
    </div>
    """
    tokens = build_design_system(archetype=DesignArchetype.OBSIDIAN_LINEAR.value)
    results = run_stress_suite(html, tokens=tokens, scenario="responsive", dark_mode=True)
    assert len(results) == 3
    assert results[0].scenario == "responsive_mobile"
    assert results[0].passed is True
