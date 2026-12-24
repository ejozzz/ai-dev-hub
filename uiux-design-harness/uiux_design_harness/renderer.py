"""Headless Playwright rendering engine for visual snapshots and layout diagnostics."""

import base64
import os
import tempfile
import time
from pathlib import Path
from typing import Optional, Dict, Any, Tuple
from playwright.sync_api import sync_playwright, Browser, Page, Playwright

from uiux_design_harness.models import RenderPreviewResult, DesignSystemTokens
from uiux_design_harness.templates import render_sandbox_html


PREVIEWS_DIR = Path.home() / ".uiux_design_harness" / "previews"


def ensure_previews_dir() -> Path:
    """Ensure directory for cached preview images exists."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    return PREVIEWS_DIR


def launch_browser(p: Playwright) -> Browser:
    """Launch headless browser using system Chrome, Edge, or bundled Chromium."""
    channels = ["chrome", "msedge", None]
    last_err = None

    for channel in channels:
        try:
            if channel:
                return p.chromium.launch(channel=channel, headless=True)
            else:
                return p.chromium.launch(headless=True)
        except Exception as e:
            last_err = e
            continue

    raise RuntimeError(f"Failed to launch headless browser across Chrome/Edge/Chromium: {last_err}")


def capture_preview(
    html_content: str,
    tokens: Optional[DesignSystemTokens] = None,
    custom_css: Optional[str] = None,
    viewport_width: int = 1200,
    viewport_height: int = 800,
    dark_mode: bool = True,
    save_file: bool = True,
    file_prefix: str = "preview",
    texture_mode: str = "grain",
) -> RenderPreviewResult:
    """Mount HTML snippet in headless browser, evaluate layout geometry, and capture Retina screenshot."""
    full_html = render_sandbox_html(
        content=html_content,
        tokens=tokens,
        custom_css=custom_css,
        dark_mode=dark_mode,
        texture_mode=texture_mode,
    )

    diagnostics = []

    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            context = browser.new_context(
                viewport={"width": viewport_width, "height": viewport_height},
                device_scale_factor=2,  # Retina high-DPI
            )
            page = context.new_page()

            # Load HTML content
            page.set_content(full_html, wait_until="load")

            # Small grace period for Tailwind CDN & Lucide icons script execution
            page.wait_for_timeout(350)

            # Measure layout metrics
            metrics = page.evaluate("""() => {
                const body = document.body;
                const container = document.getElementById('component-container');
                const rect = container ? container.getBoundingClientRect() : { width: 0, height: 0 };
                return {
                    scrollWidth: body.scrollWidth,
                    scrollHeight: body.scrollHeight,
                    clientWidth: window.innerWidth,
                    clientHeight: window.innerHeight,
                    componentWidth: rect.width,
                    componentHeight: rect.height,
                    hasHorizontalOverflow: body.scrollWidth > window.innerWidth + 2
                };
            }""")

            has_overflow = metrics.get("hasHorizontalOverflow", False)
            if has_overflow:
                diagnostics.append(
                    f"Warning: Horizontal scroll overflow detected (content width {metrics['scrollWidth']}px exceeds viewport {viewport_width}px)."
                )

            # Capture screenshot
            screenshot_bytes = page.screenshot(full_page=False)

            browser.close()

            image_path_str = None
            if save_file:
                pdir = ensure_previews_dir()
                timestamp = int(time.time() * 1000)
                filename = f"{file_prefix}_{timestamp}_{viewport_width}x{viewport_height}.png"
                img_path = pdir / filename
                img_path.write_bytes(screenshot_bytes)
                image_path_str = str(img_path)

            b64_str = f"data:image/png;base64,{base64.b64encode(screenshot_bytes).decode('utf-8')}"

            return RenderPreviewResult(
                success=True,
                image_path=image_path_str,
                image_base64=b64_str,
                viewport_width=viewport_width,
                viewport_height=viewport_height,
                scroll_height=metrics.get("scrollHeight", viewport_height),
                has_horizontal_overflow=has_overflow,
                diagnostics=diagnostics,
            )

    except Exception as e:
        return RenderPreviewResult(
            success=False,
            viewport_width=viewport_width,
            viewport_height=viewport_height,
            scroll_height=viewport_height,
            has_horizontal_overflow=False,
            diagnostics=[f"Rendering error: {str(e)}"],
        )
