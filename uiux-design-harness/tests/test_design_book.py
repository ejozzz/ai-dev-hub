"""Tests for Interactive Design System Book Generator."""

from pathlib import Path
import pytest
from uiux_design_harness.design_book import export_design_book


def test_export_design_book():
    res = export_design_book(archetype="obsidian_linear")
    assert res["success"] is True
    assert Path(res["file_path"]).exists()
    assert res["html_size_bytes"] > 5000
    content = Path(res["file_path"]).read_text(encoding="utf-8")
    assert "Interactive Design System Book" in content
    assert "Modular Typography Ladder" in content
    assert "Spring Physics Playground" in content
