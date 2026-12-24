"""Chaos Stress Tester: Evaluates component durability under extreme data, empty states, and multi-device viewports."""

import re
from typing import List, Dict, Any, Optional
from uiux_design_harness.models import StressScenarioResult, DesignSystemTokens
from uiux_design_harness.renderer import capture_preview

EXTREME_STRINGS = [
    ("long_title", "Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamter Gesellschaft"),
    ("long_name", "Dr. Bartholomew-Maximilian Montgomery-Chamberlain III, PhD, Esq."),
    ("long_number", "$999,999,999,999.00 USD"),
    ("long_email", "supercalifragilisticexpialidocious.engineering.lead@subdomain.enterprise-corporation.internal"),
]


def inject_extreme_text(html: str) -> str:
    """Inject extreme length strings into text nodes to test flexbox/grid/overflow handling."""
    modified = html
    # Replace common short mock titles / names with extreme strings
    patterns = [
        (r">\s*(?:John Doe|Jane Smith|Alex Morgan|User Name|Sarah Connor)\s*<", f">{EXTREME_STRINGS[1][1]}<"),
        (r">\s*(?:\$?[0-9]{1,4}(?:\.[0-9]{2})?)\s*<", f">{EXTREME_STRINGS[2][1]}<"),
        (r">\s*(?:Dashboard|Overview|Analytics|Settings|Project Title|Card Title)\s*<", f">{EXTREME_STRINGS[0][1]}<"),
        (r">\s*(?:user@example\.com|contact@domain\.com)\s*<", f">{EXTREME_STRINGS[3][1]}<"),
    ]

    for pat, repl in patterns:
        modified = re.sub(pat, repl, modified, flags=re.IGNORECASE)

    # If no pattern matched, append a stress badge / element
    if modified == html:
        modified = f"""<div class="mb-4 p-2 bg-red-500/10 border border-red-500/20 text-xs text-red-400 rounded">
            <strong>Stress Content Injected:</strong> {EXTREME_STRINGS[0][1]}
        </div>\n{html}"""

    return modified


def inject_empty_state(html: str) -> str:
    """Strip repeated list/table items to simulate zero/empty state."""
    # Strip table bodies
    stripped = re.sub(r"<tbody[^>]*>[\s\S]*?</tbody>", "<tbody><tr><td colspan='100' class='text-center py-8 text-muted-foreground text-sm font-medium'>No records found.</td></tr></tbody>", html, flags=re.IGNORECASE)
    # If list elements present
    stripped = re.sub(r"(<ul[^>]*>)[\s\S]*?(</ul>)", r"\1<li class='py-4 text-center text-sm text-gray-500'>No items available</li>\2", stripped, flags=re.IGNORECASE)
    return stripped


def run_stress_suite(
    html_content: str,
    tokens: Optional[DesignSystemTokens] = None,
    scenario: str = "all",
    dark_mode: bool = True,
) -> List[StressScenarioResult]:
    """Execute automated stress tests across data overflow, empty states, and responsive viewports."""
    results: List[StressScenarioResult] = []
    sc = scenario.lower().strip()

    # 1. Overflow Stress Test
    if sc in ["overflow", "all"]:
        overflow_html = inject_extreme_text(html_content)
        res = capture_preview(
            html_content=overflow_html,
            tokens=tokens,
            viewport_width=1200,
            viewport_height=800,
            dark_mode=dark_mode,
            file_prefix="stress_overflow",
        )
        passed = not res.has_horizontal_overflow
        diags = list(res.diagnostics)
        if not passed:
            diags.append("Layout breaks or overflows horizontally when receiving long uninterrupted strings.")
        else:
            diags.append("Passed: Text wraps or truncates gracefully without breaking layout bounds.")

        results.append(StressScenarioResult(
            scenario="extreme_content_overflow",
            viewport="1200x800",
            passed=passed,
            image_path=res.image_path,
            image_base64=res.image_base64,
            diagnostics=diags,
        ))

    # 2. Empty State Stress Test
    if sc in ["empty", "all"]:
        empty_html = inject_empty_state(html_content)
        res = capture_preview(
            html_content=empty_html,
            tokens=tokens,
            viewport_width=1200,
            viewport_height=800,
            dark_mode=dark_mode,
            file_prefix="stress_empty",
        )
        results.append(StressScenarioResult(
            scenario="empty_state_zero_records",
            viewport="1200x800",
            passed=res.success,
            image_path=res.image_path,
            image_base64=res.image_base64,
            diagnostics=["Evaluated visual balance when collection data is empty."],
        ))

    # 3. Responsive Breakpoints Stress Test
    if sc in ["responsive", "all"]:
        viewports = [
            ("mobile", 375, 667),
            ("tablet", 768, 1024),
            ("desktop", 1280, 800),
        ]
        for vname, w, h in viewports:
            res = capture_preview(
                html_content=html_content,
                tokens=tokens,
                viewport_width=w,
                viewport_height=h,
                dark_mode=dark_mode,
                file_prefix=f"stress_{vname}",
            )
            passed = not res.has_horizontal_overflow
            diags = list(res.diagnostics)
            if not passed:
                diags.append(f"Mobile/Responsive issue: {w}px viewport triggered horizontal scrollbar.")
            else:
                diags.append(f"Clean responsive fit at {w}x{h}px.")

            results.append(StressScenarioResult(
                scenario=f"responsive_{vname}",
                viewport=f"{w}x{h}",
                passed=passed,
                image_path=res.image_path,
                image_base64=res.image_base64,
                diagnostics=diags,
            ))

    return results
