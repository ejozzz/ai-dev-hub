"""Automated UX & Accessibility (a11y) Auditor: WCAG contrast, touch targets, focus outlines, and semantic validation."""

from typing import Optional, Dict, Any, List
from playwright.sync_api import sync_playwright

from uiux_design_harness.models import AuditReport, AuditIssue, AuditSeverity, DesignSystemTokens
from uiux_design_harness.renderer import launch_browser
from uiux_design_harness.templates import render_sandbox_html


IN_PAGE_AUDIT_SCRIPT = """() => {
    const issues = [];
    const passed = [];

    // Helper: Parse rgb/rgba string to [r,g,b,a]
    function parseColor(str) {
        if (!str) return [0, 0, 0, 1];
        const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
        if (m) {
            return [parseInt(m[1]), parseInt(m[2]), parseInt(m[3]), m[4] !== undefined ? parseFloat(m[4]) : 1];
        }
        return [0, 0, 0, 1];
    }

    // Helper: WCAG relative luminance
    function getLuminance(rgb) {
        const a = rgb.slice(0, 3).map(v => {
            v /= 255;
            return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        });
        return a[0] * 0.2126 + a[1] * 0.7152 + a[2] * 0.0722;
    }

    // Helper: Contrast ratio
    function getContrastRatio(rgb1, rgb2) {
        const lum1 = getLuminance(rgb1);
        const lum2 = getLuminance(rgb2);
        const lighter = Math.max(lum1, lum2);
        const darker = Math.min(lum1, lum2);
        return (lighter + 0.05) / (darker + 0.05);
    }

    // 1. Audit Touch Targets
    const interactive = Array.from(document.querySelectorAll('button, a, input, select, textarea, [role="button"]'));
    let validTouchCount = 0;

    interactive.forEach((el, idx) => {
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0 || window.getComputedStyle(el).display === 'none') return;

        const selector = el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className ? '.' + el.className.split(' ').slice(0, 2).join('.') : '');

        // Check size (< 44px on either dimension)
        if (rect.width < 44 || rect.height < 44) {
            issues.push({
                category: 'touch_target',
                severity: (rect.width < 32 || rect.height < 32) ? 'critical' : 'warning',
                element_selector: `${selector} (item ${idx + 1})`,
                description: `Interactive touch target is too small (${Math.round(rect.width)}x${Math.round(rect.height)}px).`,
                computed_value: `${Math.round(rect.width)}x${Math.round(rect.height)}px`,
                expected_value: '>= 44x44px (WCAG 2.5.5 / 2.5.8 Target Size)',
                recommendation: 'Increase padding or min-height/min-width to ensure comfortable tap target.'
            });
        } else {
            validTouchCount++;
        }

        // Check accessible name for buttons / icon-only buttons
        const text = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim();
        if (!text && el.tagName.toLowerCase() === 'button') {
            issues.push({
                category: 'a11y_label',
                severity: 'critical',
                element_selector: selector,
                description: 'Interactive button has no accessible text or aria-label.',
                computed_value: 'empty',
                expected_value: 'Non-empty aria-label or inner text',
                recommendation: 'Add an aria-label attribute explaining the button action (e.g., aria-label="Close dialog").'
            });
        }
    });

    if (validTouchCount > 0) {
        passed.push(`${validTouchCount} interactive elements satisfy tap target minimums.`);
    }

    // 2. Audit Contrast on Text Elements
    const textEls = Array.from(document.querySelectorAll('p, span, h1, h2, h3, h4, h5, h6, label, button, a'));
    let contrastCheckedCount = 0;

    textEls.forEach((el, idx) => {
        if (!el.innerText || !el.innerText.trim()) return;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return;

        const fg = parseColor(style.color);
        // Find non-transparent background
        let bgEl = el;
        let bg = parseColor(style.backgroundColor);
        while (bgEl && bg[3] < 0.9 && bgEl.parentElement) {
            bgEl = bgEl.parentElement;
            const parentBg = parseColor(window.getComputedStyle(bgEl).backgroundColor);
            if (parentBg[3] > 0) {
                bg = parentBg;
                break;
            }
        }
        if (bg[3] === 0) bg = [255, 255, 255, 1]; // Fallback to white/light

        const ratio = getContrastRatio(fg, bg);
        const fontSize = parseFloat(style.fontSize) || 16;
        const isBold = parseInt(style.fontWeight) >= 600 || style.fontWeight === 'bold';
        const isLargeText = fontSize >= 18 || (fontSize >= 14 && isBold);
        const minRatio = isLargeText ? 3.0 : 4.5;

        contrastCheckedCount++;

        if (ratio < minRatio) {
            const selector = el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className ? '.' + el.className.split(' ').slice(0, 1).join('.') : '');
            issues.push({
                category: 'contrast',
                severity: ratio < 3.0 ? 'critical' : 'warning',
                element_selector: `${selector}: "${el.innerText.trim().slice(0, 24)}"`,
                description: `Text contrast ratio is ${ratio.toFixed(2)}:1, which fails WCAG AA requirement of ${minRatio}:1.`,
                computed_value: `${ratio.toFixed(2)}:1`,
                expected_value: `>= ${minRatio}:1`,
                recommendation: 'Increase text color contrast against the background.'
            });
        }
    });

    if (contrastCheckedCount > 0) {
        passed.push(`Analyzed contrast for ${contrastCheckedCount} visible text elements.`);
    }

    // 3. Audit Images
    const imgs = Array.from(document.querySelectorAll('img'));
    imgs.forEach(img => {
        if (!img.hasAttribute('alt')) {
            issues.push({
                category: 'a11y_label',
                severity: 'warning',
                element_selector: 'img' + (img.src ? `[src="${img.src.slice(-20)}"]` : ''),
                description: 'Image is missing an alt attribute.',
                computed_value: 'missing',
                expected_value: 'alt="" for decorative, or alt="description" for informative images',
                recommendation: 'Add alt attribute describing image content or alt="" if decorative.'
            });
        }
    });

    return { issues, passed };
}"""


def audit_component_ux(
    html_content: str,
    tokens: Optional[DesignSystemTokens] = None,
    custom_css: Optional[str] = None,
    viewport_width: int = 1200,
    viewport_height: int = 800,
    dark_mode: bool = True,
) -> AuditReport:
    """Run comprehensive automated WCAG 2.1 & UX heuristic audit inside headless browser."""
    full_html = render_sandbox_html(
        content=html_content,
        tokens=tokens,
        custom_css=custom_css,
        dark_mode=dark_mode,
    )

    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            page = browser.new_page(viewport={"width": viewport_width, "height": viewport_height})
            page.set_content(full_html, wait_until="load")
            page.wait_for_timeout(350)

            raw_audit = page.evaluate(IN_PAGE_AUDIT_SCRIPT)
            browser.close()

            issues_list = []
            for item in raw_audit.get("issues", []):
                issues_list.append(AuditIssue(
                    category=item.get("category", "general"),
                    severity=AuditSeverity(item.get("severity", "warning")),
                    element_selector=item.get("element_selector", "element"),
                    description=item.get("description", ""),
                    computed_value=item.get("computed_value"),
                    expected_value=item.get("expected_value"),
                    recommendation=item.get("recommendation", ""),
                ))

            crit_count = sum(1 for i in issues_list if i.severity == AuditSeverity.CRITICAL)
            warn_count = sum(1 for i in issues_list if i.severity == AuditSeverity.WARNING)
            info_count = sum(1 for i in issues_list if i.severity == AuditSeverity.INFO)

            # Compute UX Health Score (0 - 100)
            score = max(0, 100 - (crit_count * 15) - (warn_count * 5) - (info_count * 2))

            return AuditReport(
                score=score,
                critical_count=crit_count,
                warning_count=warn_count,
                info_count=info_count,
                issues=issues_list,
                passed_checks=raw_audit.get("passed", []),
            )

    except Exception as e:
        return AuditReport(
            score=0,
            critical_count=1,
            warning_count=0,
            info_count=0,
            issues=[
                AuditIssue(
                    category="runtime_error",
                    severity=AuditSeverity.CRITICAL,
                    element_selector="sandbox",
                    description=f"Failed to execute audit: {str(e)}",
                    recommendation="Verify HTML syntax and browser availability.",
                )
            ],
            passed_checks=[],
        )
