"""HTML & CSS Sandbox Templates for headless Playwright rendering with texture & mesh support."""

import json
from typing import Optional
from uiux_design_harness.models import DesignSystemTokens
from uiux_design_harness.aesthetic_engine import build_design_system, DesignArchetype
from uiux_design_harness.textures import generate_procedural_textures


def render_sandbox_html(
    content: str,
    tokens: Optional[DesignSystemTokens] = None,
    custom_css: Optional[str] = None,
    dark_mode: bool = True,
    center_content: bool = True,
    texture_mode: str = "grain",  # "grain", "mesh", "dots", "grid", "none"
) -> str:
    """Wrap component snippet in a rich HTML sandbox with Tailwind, Google Fonts, Lucide icons, and tactile textures."""
    if not tokens:
        tokens = build_design_system(
            archetype=DesignArchetype.OBSIDIAN_LINEAR.value if dark_mode else DesignArchetype.WARM_EDITORIAL.value,
            mode="dark" if dark_mode else "light",
        )

    c = tokens.colors
    r = tokens.radius
    s = tokens.shadows
    t = tokens.typography
    mode_str = "dark" if dark_mode or tokens.mode == "dark" else "light"

    tailwind_colors = {
        "bg": c.background,
        "background": c.background,
        "surface": c.surface,
        "surface-hover": c.surface_hover,
        "border": c.border,
        "border-subtle": c.border_subtle,
        "primary": {
            "DEFAULT": c.primary,
            "hover": c.primary_hover,
            "fg": c.primary_foreground,
        },
        "secondary": {
            "DEFAULT": c.secondary,
            "fg": c.secondary_foreground,
        },
        "accent": c.accent,
        "muted": c.muted,
        "text-primary": c.text_primary,
        "text-secondary": c.text_secondary,
        "text-muted": c.text_muted,
    }

    # Generate procedural texture assets
    textures = generate_procedural_textures(
        color_primary=c.primary,
        color_accent=c.accent,
        color_surface=c.surface,
        color_background=c.background,
        mode=mode_str,
    )

    texture_body_css = ""
    texture_overlay_html = ""

    if texture_mode == "grain":
        texture_overlay_html = f"""
        <div id="grain-overlay" style="
          position: fixed;
          inset: 0;
          width: 100vw;
          height: 100vh;
          pointer-events: none;
          z-index: 9999;
          opacity: 0.04;
          mix-blend-mode: overlay;
          background-image: url('{textures['noise_data_uri']}');
          background-repeat: repeat;
        "></div>
        """
    elif texture_mode == "mesh":
        texture_body_css = textures["mesh_css"]
        texture_overlay_html = f"""
        <div id="grain-overlay" style="
          position: fixed;
          inset: 0;
          width: 100vw;
          height: 100vh;
          pointer-events: none;
          z-index: 9999;
          opacity: 0.03;
          mix-blend-mode: overlay;
          background-image: url('{textures['noise_data_uri']}');
          background-repeat: repeat;
        "></div>
        """
    elif texture_mode == "dots":
        texture_body_css = f"background-color: {c.background};\n" + textures["dot_matrix_css"]
    elif texture_mode == "grid":
        texture_body_css = f"background-color: {c.background};\n" + textures["grid_lines_css"]
    else:
        texture_body_css = f"background-color: {c.background};"

    container_class = "min-h-screen flex items-center justify-center p-8" if center_content else "min-h-screen p-8"
    dark_class = "dark" if dark_mode or tokens.mode == "dark" else ""

    html_doc = f"""<!DOCTYPE html>
<html lang="en" class="{dark_class}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>UI/UX Design Preview - {tokens.name}</title>
  
  <!-- Curated Google Fonts -->
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600&family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,600;1,6..72,400&family=Outfit:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@400;500;700&family=Space+Mono:wght@400;700&family=Syne:wght@600;700;800&display=swap" rel="stylesheet">
  
  <!-- Tailwind CSS Play CDN -->
  <script src="https://cdn.tailwindcss.com"></script>
  <script>
    tailwind.config = {{
      darkMode: 'class',
      theme: {{
        extend: {{
          colors: {json.dumps(tailwind_colors)},
          fontFamily: {{
            sans: [{t.font_family_sans}],
            serif: [{t.font_family_serif}],
            mono: [{t.font_family_mono}],
          }},
          borderRadius: {{
            sm: '{r.sm}',
            md: '{r.md}',
            lg: '{r.lg}',
            xl: '{r.xl}',
          }},
          boxShadow: {{
            sm: '{s.sm}',
            md: '{s.md}',
            lg: '{s.lg}',
            glow: '{s.glow}',
          }}
        }}
      }}
    }};
  </script>

  <!-- Lucide Icons -->
  <script src="https://unpkg.com/lucide@latest"></script>

  <style>
    :root {{
      --color-bg: {c.background};
      --color-surface: {c.surface};
      --color-border: {c.border};
      --color-primary: {c.primary};
      --color-accent: {c.accent};
      --color-text-primary: {c.text_primary};
      --color-text-secondary: {c.text_secondary};
      --font-sans: {t.font_family_sans};
      --font-serif: {t.font_family_serif};
      --font-mono: {t.font_family_mono};
    }}

    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}

    body {{
      {texture_body_css}
      color: {c.text_primary};
      font-family: {t.font_family_sans};
      min-height: 100vh;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
      overflow-x: hidden;
      position: relative;
    }}

    /* Directional Rim Light Class */
    .rim-light {{
      {textures["rim_light_css"]}
    }}

    /* Corner Bracket Clip Class */
    .corner-bracket {{
      {textures["corner_bracket_css"]}
    }}

    /* Custom CSS Overrides */
    {custom_css or ""}
  </style>
</head>
<body class="antialiased selection:bg-primary selection:text-white">
  {texture_overlay_html}
  <div id="harness-root" class="{container_class} relative z-10">
    <div id="component-container" class="w-full max-w-5xl transition-all">
      {content}
    </div>
  </div>

  <script>
    if (window.lucide) {{
      lucide.createIcons();
    }}
  </script>
</body>
</html>"""
    return html_doc
