"""Vision Deficiency & Colorblind Simulator: SVG color matrices simulating Protanopia, Deuteranopia, Tritanopia, and Achromatopsia."""

import base64
import io
import time
from pathlib import Path
from typing import Optional, Dict, Any, List
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

from uiux_design_harness.models import DesignSystemTokens
from uiux_design_harness.templates import render_sandbox_html
from uiux_design_harness.renderer import launch_browser, ensure_previews_dir

COLORBLIND_MATRICES = {
    "Protanopia (Red-Blind)": "0.56667 0.43333 0 0 0  0.55833 0.44167 0 0 0  0 0.24167 0.75833 0 0  0 0 0 1 0",
    "Deuteranopia (Green-Blind)": "0.625 0.375 0 0 0  0.7 0.3 0 0 0  0 0.3 0.7 0 0  0 0 0 1 0",
    "Tritanopia (Blue-Blind)": "0.95 0.05 0 0 0  0 0.43333 0.56667 0 0  0 0.475 0.525 0 0  0 0 0 1 0",
    "Achromatopsia (Monochrome)": "0.299 0.587 0.114 0 0  0.299 0.587 0.114 0 0  0.299 0.587 0.114 0 0  0 0 0 1 0",
}


def simulate_color_deficiencies(
    html_content: str,
    tokens: Optional[DesignSystemTokens] = None,
    dark_mode: bool = True,
    viewport_width: int = 600,
    viewport_height: int = 400,
) -> Dict[str, Any]:
    """Render component through 4 color deficiency filters, stitching into a 2x2 comparison grid."""
    captured_quads: List[Tuple[str, Image.Image]] = []

    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            context = browser.new_context(
                viewport={"width": viewport_width, "height": viewport_height},
                device_scale_factor=2,
            )
            page = context.new_page()

            for name, matrix_values in COLORBLIND_MATRICES.items():
                svg_filter = f"""
                <svg id="cb-filter" style="display:none">
                  <filter id="cbFilter">
                    <feColorMatrix type="matrix" values="{matrix_values}"/>
                  </filter>
                </svg>
                """
                filter_css = f"""
                html {{
                    filter: url(#cbFilter);
                    -webkit-filter: url(#cbFilter);
                }}
                """
                full_html = render_sandbox_html(
                    content=html_content + svg_filter,
                    tokens=tokens,
                    custom_css=filter_css,
                    dark_mode=dark_mode,
                    center_content=True,
                )
                page.set_content(full_html, wait_until="load")
                page.wait_for_timeout(200)

                img_bytes = page.screenshot()
                captured_quads.append((name, Image.open(io.BytesIO(img_bytes))))

            browser.close()

        # Stitch into 2x2 grid with Pillow
        frame_w, frame_h = captured_quads[0][1].size
        header_h = 36
        cell_h = frame_h + header_h
        grid_w = frame_w * 2
        grid_h = cell_h * 2

        bg_color = (15, 17, 23, 255) if dark_mode else (245, 245, 247, 255)
        text_color = (240, 240, 245, 255) if dark_mode else (20, 20, 25, 255)
        divider_color = (40, 44, 55, 255) if dark_mode else (220, 220, 225, 255)

        grid_img = Image.new("RGBA", (grid_w, grid_h), bg_color)
        draw = ImageDraw.Draw(grid_img)

        # Positions for 2x2: (0,0), (1,0), (0,1), (1,1)
        coords = [(0, 0), (frame_w, 0), (0, cell_h), (frame_w, cell_h)]

        for (label, img), (cx, cy) in zip(captured_quads, coords):
            # Draw header
            draw.text((cx + 16, cy + 10), label, fill=text_color)
            draw.line([(cx, cy + header_h), (cx + frame_w, cy + header_h)], fill=divider_color, width=2)
            # Paste image
            grid_img.paste(img, (cx, cy + header_h))

        # Cross dividing lines
        draw.line([(frame_w, 0), (frame_w, grid_h)], fill=divider_color, width=2)
        draw.line([(0, cell_h), (grid_w, cell_h)], fill=divider_color, width=2)

        # Save to file
        pdir = ensure_previews_dir()
        timestamp = int(time.time() * 1000)
        filename = f"colorblind_quad_{timestamp}.png"
        out_path = pdir / filename
        grid_img.save(out_path, format="PNG")

        buf = io.BytesIO()
        grid_img.save(buf, format="PNG")
        b64_str = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"

        return {
            "success": True,
            "image_path": str(out_path),
            "image_base64": b64_str,
            "conditions_tested": list(COLORBLIND_MATRICES.keys()),
            "grid_width": grid_w,
            "grid_height": grid_h,
        }

    except Exception as e:
        return {
            "success": False,
            "error": f"Colorblind simulation failed: {str(e)}",
            "conditions_tested": [],
        }
