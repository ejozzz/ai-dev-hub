"""Procedural Visual Texture & Micro-Craft Engine: SVG grain, mesh gradients, rim lighting, and tactile surfaces."""

import base64
from typing import Dict, Any, Optional


def generate_svg_noise_data_uri(
    base_frequency: float = 0.75,
    num_octaves: int = 3,
    opacity: float = 0.05,
    blend_mode: str = "overlay",
) -> str:
    """Generate inline SVG noise filter data URI for film grain and paper/matte tactile feel."""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">
  <filter id="noiseFilter">
    <feTurbulence type="fractalNoise" baseFrequency="{base_frequency}" numOctaves="{num_octaves}" stitchTiles="stitch"/>
    <feColorMatrix type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 {opacity} 0"/>
  </filter>
  <rect width="100%" height="100%" filter="url(#noiseFilter)"/>
</svg>"""
    encoded = base64.b64encode(svg.encode("utf-8")).decode("utf-8")
    return f"data:image/svg+xml;base64,{encoded}"


def generate_mesh_gradient_css(
    color_primary: str,
    color_accent: str,
    color_surface: str,
    color_background: str,
    mode: str = "dark",
) -> str:
    """Generate subtle, non-intrusive chromatic mesh gradient background."""
    if mode == "dark":
        return f"""
        background-color: {color_background};
        background-image: 
          radial-gradient(at 15% 15%, {color_primary}26 0px, transparent 55%),
          radial-gradient(at 85% 20%, {color_accent}20 0px, transparent 50%),
          radial-gradient(at 50% 85%, {color_surface}40 0px, transparent 65%),
          radial-gradient(at 90% 85%, {color_primary}15 0px, transparent 45%);
        background-attachment: fixed;
        """
    else:
        return f"""
        background-color: {color_background};
        background-image: 
          radial-gradient(at 10% 10%, {color_primary}15 0px, transparent 50%),
          radial-gradient(at 90% 15%, {color_accent}12 0px, transparent 45%),
          radial-gradient(at 50% 90%, {color_surface}30 0px, transparent 60%);
        background-attachment: fixed;
        """


def generate_procedural_textures(
    texture_type: str = "grain",
    color_primary: str = "#6366f1",
    color_accent: str = "#38bdf8",
    color_surface: str = "#0f1012",
    color_background: str = "#08090a",
    mode: str = "dark",
    grain_opacity: float = 0.05,
) -> Dict[str, Any]:
    """Assemble complete tactile texture styles, including CSS classes and noise overlays."""
    noise_uri = generate_svg_noise_data_uri(opacity=grain_opacity)
    mesh_css = generate_mesh_gradient_css(color_primary, color_accent, color_surface, color_background, mode)

    # 1px Directional Rim Light Gradient
    if mode == "dark":
        rim_light_css = """
        background: linear-gradient(135deg, rgba(255, 255, 255, 0.08) 0%, rgba(255, 255, 255, 0.01) 100%);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-top-color: rgba(255, 255, 255, 0.18);
        box-shadow: 0 4px 20px -2px rgba(0, 0, 0, 0.7), inset 0 1px 0 0 rgba(255, 255, 255, 0.12);
        """
    else:
        rim_light_css = """
        background: #ffffff;
        border: 1px solid rgba(0, 0, 0, 0.06);
        border-top-color: rgba(255, 255, 255, 0.9);
        box-shadow: 0 4px 16px -2px rgba(0, 0, 0, 0.05), inset 0 1px 0 0 #ffffff;
        """

    # Dot-Matrix & Grid Backgrounds
    dot_color = "rgba(255,255,255,0.08)" if mode == "dark" else "rgba(0,0,0,0.06)"
    dot_matrix_css = f"""
    background-image: radial-gradient({dot_color} 1px, transparent 1px);
    background-size: 24px 24px;
    """

    grid_color = "rgba(255,255,255,0.04)" if mode == "dark" else "rgba(0,0,0,0.03)"
    grid_lines_css = f"""
    background-image: 
      linear-gradient(to right, {grid_color} 1px, transparent 1px),
      linear-gradient(to bottom, {grid_color} 1px, transparent 1px);
    background-size: 32px 32px;
    """

    # Industrial Corner Bracket Clip
    corner_bracket_css = """
    position: relative;
    clip-path: polygon(
      0 8px, 8px 0, 
      calc(100% - 8px) 0, 100% 8px, 
      100% calc(100% - 8px), calc(100% - 8px) 100%, 
      8px 100%, 0 calc(100% - 8px)
    );
    """

    return {
        "noise_data_uri": noise_uri,
        "mesh_css": mesh_css,
        "rim_light_css": rim_light_css,
        "dot_matrix_css": dot_matrix_css,
        "grid_lines_css": grid_lines_css,
        "corner_bracket_css": corner_bracket_css,
        "utility_classes": {
            "texture_grain": "relative after:content-[''] after:absolute after:inset-0 after:pointer-events-none after:opacity-40 after:mix-blend-overlay",
            "rim_card": "border border-white/10 border-t-white/20 shadow-xl",
            "tactile_button": "active:scale-[0.98] transition-transform duration-75",
        },
    }
