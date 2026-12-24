"""Dual-Theme Split-Screen Canvas: Simultaneously renders and stitches Dark and Light mode side-by-side."""

import base64
import io
import time
from pathlib import Path
from typing import Optional, Dict, Any
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

from uiux_design_harness.models import DesignSystemTokens
from uiux_design_harness.aesthetic_engine import build_design_system, DesignArchetype
from uiux_design_harness.templates import render_sandbox_html
from uiux_design_harness.renderer import launch_browser, ensure_previews_dir


def render_theme_duo(
    html_content: str,
    archetype: Optional[str] = None,
    viewport_width: int = 700,
    viewport_height: int = 500,
    custom_css: Optional[str] = None,
) -> Dict[str, Any]:
    """Mount and render component in both Dark and Light themes simultaneously, stitching into a dual-theme canvas."""
    arch_key = archetype or DesignArchetype.OBSIDIAN_LINEAR.value
    dark_tokens = build_design_system(archetype=arch_key, mode="dark")
    light_tokens = build_design_system(archetype=arch_key, mode="light")

    dark_html = render_sandbox_html(
        content=html_content,
        tokens=dark_tokens,
        custom_css=custom_css,
        dark_mode=True,
        center_content=True,
    )
    light_html = render_sandbox_html(
        content=html_content,
        tokens=light_tokens,
        custom_css=custom_css,
        dark_mode=False,
        center_content=True,
    )

    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            context = browser.new_context(
                viewport={"width": viewport_width, "height": viewport_height},
                device_scale_factor=2,
            )
            page = context.new_page()

            # Render Dark
            page.set_content(dark_html, wait_until="load")
            page.wait_for_timeout(300)
            dark_bytes = page.screenshot()
            dark_img = Image.open(io.BytesIO(dark_bytes))

            # Render Light
            page.set_content(light_html, wait_until="load")
            page.wait_for_timeout(300)
            light_bytes = page.screenshot()
            light_img = Image.open(io.BytesIO(light_bytes))

            browser.close()

        # Stitch Side-by-Side
        frame_w, frame_h = dark_img.size
        header_h = 40
        canvas_w = frame_w * 2
        canvas_h = frame_h + header_h

        canvas = Image.new("RGBA", (canvas_w, canvas_h), (10, 12, 16, 255))
        draw = ImageDraw.Draw(canvas)

        # Left: Dark
        draw.text((24, 12), f"DARK MODE // {dark_tokens.name}", fill=(240, 240, 245, 255))
        canvas.paste(dark_img, (0, header_h))

        # Right: Light
        draw.text((frame_w + 24, 12), f"LIGHT MODE // {light_tokens.name}", fill=(200, 200, 210, 255))
        canvas.paste(light_img, (frame_w, header_h))

        # Dividing Lines
        draw.line([(0, header_h), (canvas_w, header_h)], fill=(40, 44, 55, 255), width=2)
        draw.line([(frame_w, 0), (frame_w, canvas_h)], fill=(40, 44, 55, 255), width=2)

        # Save to disk
        pdir = ensure_previews_dir()
        timestamp = int(time.time() * 1000)
        filename = f"theme_duo_{timestamp}.png"
        out_path = pdir / filename
        canvas.save(out_path, format="PNG")

        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        b64_str = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"

        return {
            "success": True,
            "image_path": str(out_path),
            "image_base64": b64_str,
            "canvas_width": canvas_w,
            "canvas_height": canvas_h,
            "archetype": arch_key,
        }

    except Exception as e:
        return {
            "success": False,
            "error": f"Theme duo render failed: {str(e)}",
        }
