"""Interactive State Matrix: Captures micro-interaction states (idle, hover, active, focus, disabled) in a stitched strip."""

import base64
import time
from pathlib import Path
from typing import Optional, Dict, Any, List
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from uiux_design_harness.models import DesignSystemTokens
from uiux_design_harness.templates import render_sandbox_html
from uiux_design_harness.renderer import launch_browser, ensure_previews_dir


def capture_interaction_matrix(
    html_content: str,
    target_selector: str = "button, a, input, [role='button']",
    tokens: Optional[DesignSystemTokens] = None,
    dark_mode: bool = True,
    viewport_width: int = 500,
    viewport_height: int = 240,
    save_file: bool = True,
) -> Dict[str, Any]:
    """Capture component across idle, hover, active (mousedown), focus-visible, and disabled states, stitching into a comparative strip."""
    states = ["1. Idle / Default", "2. Hover", "3. Active / Pressed", "4. Focused", "5. Disabled"]
    captured_images: List[Image.Image] = []
    diagnostics = []

    full_html = render_sandbox_html(
        content=html_content,
        tokens=tokens,
        dark_mode=dark_mode,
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
            page.set_content(full_html, wait_until="load")
            page.wait_for_timeout(350)

            # Check if target element exists
            target = page.locator(target_selector).first
            has_target = target.count() > 0

            # 1. Idle State
            img_bytes = page.screenshot()
            captured_images.append(Image.open(Path(ensure_previews_dir()) / "temp_idle.png") if False else Image.frombytes("RGBA", (1, 1), b"\x00\x00\x00\x00"))
            # Save bytes to PIL Image directly via BytesIO
            import io
            captured_images = [Image.open(io.BytesIO(img_bytes))]

            if has_target:
                # 2. Hover State
                try:
                    target.hover(timeout=1000)
                    page.wait_for_timeout(100)
                    hover_bytes = page.screenshot()
                    captured_images.append(Image.open(io.BytesIO(hover_bytes)))
                except Exception:
                    captured_images.append(captured_images[0].copy())
                    diagnostics.append("Could not hover on target element.")

                # 3. Active / Pressed State (dispatch mousedown)
                try:
                    box = target.bounding_box()
                    if box:
                        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                        page.mouse.down()
                        page.wait_for_timeout(100)
                        active_bytes = page.screenshot()
                        captured_images.append(Image.open(io.BytesIO(active_bytes)))
                        page.mouse.up()
                    else:
                        captured_images.append(captured_images[0].copy())
                except Exception:
                    captured_images.append(captured_images[0].copy())

                # 4. Focused State
                try:
                    target.focus(timeout=1000)
                    page.wait_for_timeout(100)
                    focus_bytes = page.screenshot()
                    captured_images.append(Image.open(io.BytesIO(focus_bytes)))
                except Exception:
                    captured_images.append(captured_images[0].copy())

                # 5. Disabled State (inject disabled attribute via JS)
                try:
                    page.evaluate(f"""() => {{
                        const el = document.querySelector("{target_selector}");
                        if (el) {{
                            el.setAttribute("disabled", "true");
                            el.setAttribute("aria-disabled", "true");
                            el.classList.add("opacity-40", "pointer-events-none", "cursor-not-allowed");
                        }}
                    }}""")
                    page.wait_for_timeout(100)
                    disabled_bytes = page.screenshot()
                    captured_images.append(Image.open(io.BytesIO(disabled_bytes)))
                except Exception:
                    captured_images.append(captured_images[0].copy())
            else:
                diagnostics.append(f"No interactive elements matched selector '{target_selector}'. Replicated idle frame.")
                while len(captured_images) < 5:
                    captured_images.append(captured_images[0].copy())

            browser.close()

        # Stitch all 5 states horizontally into a single strip with labels
        frame_w, frame_h = captured_images[0].size
        header_h = 36
        strip_w = frame_w * 5
        strip_h = frame_h + header_h

        bg_color = (15, 17, 23, 255) if dark_mode else (245, 245, 247, 255)
        text_color = (240, 240, 245, 255) if dark_mode else (20, 20, 25, 255)
        divider_color = (40, 44, 55, 255) if dark_mode else (220, 220, 225, 255)

        strip = Image.new("RGBA", (strip_w, strip_h), bg_color)
        draw = ImageDraw.Draw(strip)

        for i, (state_name, img) in enumerate(zip(states, captured_images)):
            x_offset = i * frame_w
            # Draw header label
            draw.text((x_offset + 16, 10), state_name, fill=text_color)
            if i > 0:
                # Vertical dividing line
                draw.line([(x_offset, 0), (x_offset, strip_h)], fill=divider_color, width=2)
            # Paste frame
            strip.paste(img, (x_offset, header_h))

        # Bottom horizontal border for header
        draw.line([(0, header_h), (strip_w, header_h)], fill=divider_color, width=2)

        # Output file & Base64
        pdir = ensure_previews_dir()
        timestamp = int(time.time() * 1000)
        filename = f"matrix_{timestamp}.png"
        out_path = pdir / filename
        strip.save(out_path, format="PNG")

        buf = io.BytesIO()
        strip.save(buf, format="PNG")
        b64_str = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"

        return {
            "success": True,
            "image_path": str(out_path),
            "image_base64": b64_str,
            "states_captured": states,
            "strip_width": strip_w,
            "strip_height": strip_h,
            "diagnostics": diagnostics,
        }

    except Exception as e:
        return {
            "success": False,
            "error": f"State matrix capture failed: {str(e)}",
            "diagnostics": [str(e)],
        }
