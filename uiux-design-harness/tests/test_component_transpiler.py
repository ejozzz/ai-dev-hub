"""Tests for Universal Component Transpiler."""

import pytest
from uiux_design_harness.component_transpiler import transpile_component


def test_transpile_to_react():
    html = """
    <div class="p-6 bg-slate-900 text-white rounded-lg">
        <h2 class="text-xl font-bold">Metric Card</h2>
        <input class="p-2 border" type="text" placeholder="Filter">
        <i data-lucide="arrow-right" class="w-4 h-4"></i>
        <button class="mt-4 px-4 py-2 bg-indigo-600 rounded">Submit</button>
    </div>
    """
    res = transpile_component(html, target_framework="react", component_name="MetricCard")
    assert res["success"] is True
    code = res["code"]
    assert "className=" in code
    assert "interface MetricCardProps" in code
    assert "<ArrowRight" in code
    assert "import { ArrowRight } from 'lucide-react';" in code
    assert "<input className=\"p-2 border\" type=\"text\" placeholder=\"Filter\" />" in code


def test_transpile_to_vue():
    html = "<div class='p-4'><h1>Title</h1></div>"
    res = transpile_component(html, target_framework="vue", component_name="TestComp")
    assert res["success"] is True
    assert "<script setup lang=\"ts\">" in res["code"]
    assert "<template>" in res["code"]


def test_transpile_to_svelte():
    html = "<div class='p-4'><h1>Title</h1></div>"
    res = transpile_component(html, target_framework="svelte", component_name="TestComp")
    assert res["success"] is True
    assert "$props()" in res["code"]


def test_transpile_to_flutter():
    html = "<div class='p-4 bg-slate-900 text-white'><h1>Overview</h1><p>Active</p></div>"
    res = transpile_component(html, target_framework="flutter", component_name="OverviewCard")
    assert res["success"] is True
    assert "StatelessWidget" in res["code"]
    assert "Card(" in res["code"]
    assert "Text(" in res["code"]
