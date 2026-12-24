"""Visual Craft & Design Heuristic Critic: Algorithmic assessment of typographic dynamic range, negative space, color entropy, and 8pt grid alignment."""

from typing import Optional, Dict, Any, List
from playwright.sync_api import sync_playwright

from uiux_design_harness.models import DesignSystemTokens
from uiux_design_harness.renderer import launch_browser
from uiux_design_harness.templates import render_sandbox_html


IN_PAGE_CRAFT_CRITIQUE_SCRIPT = """() => {
    const feedback = [];
    const strengths = [];

    // 1. Evaluate Typographic Hierarchy & Dynamic Range
    const allTextEls = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, h6, p, span, button, a, label'));
    const fontSizes = allTextEls
        .map(el => parseFloat(window.getComputedStyle(el).fontSize) || 16)
        .filter(sz => sz > 0);

    const minSize = fontSizes.length ? Math.min(...fontSizes) : 16;
    const maxSize = fontSizes.length ? Math.max(...fontSizes) : 16;
    const typeDynamicRatio = minSize > 0 ? (maxSize / minSize) : 1.0;

    let typeScore = 25;
    if (typeDynamicRatio < 1.35) {
        typeScore = 8;
        feedback.push({
            dimension: 'typography_hierarchy',
            severity: 'critical',
            finding: `Weak typographic contrast (Ratio: ${typeDynamicRatio.toFixed(2)}x, Max: ${maxSize}px, Min: ${minSize}px).`,
            recommendation: 'Increase scale difference between headings and body text (aim for >= 2.0x dynamic range for dramatic optical hierarchy).'
        });
    } else if (typeDynamicRatio < 1.7) {
        typeScore = 18;
        feedback.push({
            dimension: 'typography_hierarchy',
            severity: 'warning',
            finding: `Moderate typographic contrast (${typeDynamicRatio.toFixed(2)}x). Hierarchy could be punchier.`,
            recommendation: 'Consider increasing H1 size or adopting a modular scale ratio (Major Third 1.25x or Perfect Fourth 1.33x).'
        });
    } else {
        typeScore = 25;
        strengths.push(`Dramatic typographic dynamic range (${typeDynamicRatio.toFixed(2)}x from ${minSize}px to ${maxSize}px). Clear visual anchor.`);
    }

    // 2. Evaluate Color Palette Discipline & Entropy
    const allEls = Array.from(document.querySelectorAll('*'));
    const uniqueColors = new Set();
    
    function rgbToHexStr(rgbStr) {
        const m = rgbStr.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
        if (!m) return null;
        const r = parseInt(m[1]).toString(16).padStart(2, '0');
        const g = parseInt(m[2]).toString(16).padStart(2, '0');
        const b = parseInt(m[3]).toString(16).padStart(2, '0');
        return '#' + r + g + b;
    }

    allEls.forEach(el => {
        const style = window.getComputedStyle(el);
        const c1 = rgbToHexStr(style.color);
        const c2 = rgbToHexStr(style.backgroundColor);
        const c3 = rgbToHexStr(style.borderColor);
        if (c1 && c1 !== '#000000' && c1 !== '#ffffff') uniqueColors.add(c1);
        if (c2 && c2 !== '#000000' && c2 !== '#ffffff' && style.backgroundColor !== 'rgba(0, 0, 0, 0)') uniqueColors.add(c2);
        if (c3 && c3 !== '#000000' && c3 !== '#ffffff' && parseFloat(style.borderWidth) > 0) uniqueColors.add(c3);
    });

    const colorCount = uniqueColors.size;
    let colorScore = 25;
    if (colorCount > 9) {
        colorScore = 10;
        feedback.push({
            dimension: 'color_discipline',
            severity: 'critical',
            finding: `High color entropy: Found ${colorCount} distinct non-monochrome colors. Layout lacks palette discipline.`,
            recommendation: 'Eliminate arbitrary hex colors. Consolidate to 1 primary accent, 1 secondary, and 1 surface border tone.'
        });
    } else if (colorCount > 6) {
        colorScore = 18;
        feedback.push({
            dimension: 'color_discipline',
            severity: 'warning',
            finding: `Elevated color count (${colorCount} colors). Watch for palette drift.`,
            recommendation: 'Ensure all accents serve a specific functional or semantic status purpose.'
        });
    } else {
        colorScore = 25;
        strengths.push(`Disciplined color harmony (${colorCount} cohesive tones). Clean and focused.`);
    }

    // 3. Evaluate 4px / 8px Grid Alignment Adherence
    let gridChecked = 0;
    let gridPassed = 0;
    allEls.slice(0, 40).forEach(el => {
        const style = window.getComputedStyle(el);
        ['paddingTop', 'paddingLeft', 'marginTop', 'marginLeft', 'gap'].forEach(prop => {
            const val = parseFloat(style[prop]) || 0;
            if (val > 0) {
                gridChecked++;
                if (val % 4 === 0) gridPassed++;
            }
        });
    });

    const gridAdherencePct = gridChecked > 0 ? Math.round((gridPassed / gridChecked) * 100) : 100;
    let gridScore = 25;
    if (gridAdherencePct < 70) {
        gridScore = 10;
        feedback.push({
            dimension: 'modular_grid_alignment',
            severity: 'warning',
            finding: `Low 4px/8px grid adherence (${gridAdherencePct}% of spacing values snap to grid).`,
            recommendation: 'Snap all arbitrary paddings and margins to standard 4px multiples (p-2, p-3, p-4, p-6, p-8).'
        });
    } else {
        gridScore = 25;
        strengths.push(`High modular grid discipline (${gridAdherencePct}% of spacings conform to 4px/8px multiples).`);
    }

    // 4. Negative Space & Breathing Room
    const container = document.getElementById('component-container') || document.body;
    const contRect = container.getBoundingClientRect();
    const winW = window.innerWidth;
    const winH = window.innerHeight;
    const widthRatio = contRect.width / winW;

    let spaceScore = 25;
    if (widthRatio > 0.96 && contRect.width > 450) {
        spaceScore = 12;
        feedback.push({
            dimension: 'negative_space',
            severity: 'warning',
            finding: `Claustrophobic horizontal fit (${Math.round(widthRatio * 100)}% of viewport width). Content is touching screen edges.`,
            recommendation: 'Add horizontal padding to container or constrain max-width (e.g. max-w-4xl / max-w-5xl) for breathing room.'
        });
    } else {
        spaceScore = 25;
        strengths.push('Healthy negative space and visual breathing room around primary container.');
    }

    const totalCraftScore = Math.max(0, Math.min(100, typeScore + colorScore + gridScore + spaceScore));

    return {
        craft_score: totalCraftScore,
        typographic_ratio: parseFloat(typeDynamicRatio.toFixed(2)),
        unique_colors_count: colorCount,
        grid_adherence_percent: gridAdherencePct,
        feedback,
        strengths
    };
}"""


def critique_visual_craft(
    html_content: str,
    tokens: Optional[DesignSystemTokens] = None,
    dark_mode: bool = True,
    viewport_width: int = 1200,
    viewport_height: int = 800,
) -> Dict[str, Any]:
    """Execute in-depth visual craft critique: typography dynamic range, color entropy, grid alignment, negative space."""
    full_html = render_sandbox_html(
        content=html_content,
        tokens=tokens,
        dark_mode=dark_mode,
        center_content=True,
    )

    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            page = browser.new_page(viewport={"width": viewport_width, "height": viewport_height})
            page.set_content(full_html, wait_until="load")
            page.wait_for_timeout(350)

            result = page.evaluate(IN_PAGE_CRAFT_CRITIQUE_SCRIPT)
            browser.close()

            # Assign craft grade
            score = result.get("craft_score", 0)
            if score >= 90:
                grade = "Elite (A+)"
            elif score >= 80:
                grade = "Senior Craft (A)"
            elif score >= 70:
                grade = "Competent (B)"
            elif score >= 60:
                grade = "Needs Refinement (C)"
            else:
                grade = "Generic AI-Slop (D)"

            result["grade"] = grade
            result["success"] = True
            return result

    except Exception as e:
        return {
            "success": False,
            "craft_score": 0,
            "grade": "Error",
            "error": f"Craft critique failed: {str(e)}",
            "feedback": [{"dimension": "runtime", "severity": "critical", "finding": str(e), "recommendation": "Check HTML structure."}],
            "strengths": [],
        }
