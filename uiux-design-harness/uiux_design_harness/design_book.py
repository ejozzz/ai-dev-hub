"""Interactive Design System Book Generator: Self-contained, single-file Storybook application with theme toggles, swatches, typography ladders, and component galleries."""

import json
import time
from pathlib import Path
from typing import Optional, Dict, Any

from uiux_design_harness.models import DesignSystemTokens
from uiux_design_harness.aesthetic_engine import (
    build_design_system,
    DesignArchetype,
    contrast_ratio,
)
from uiux_design_harness.textures import generate_procedural_textures
from uiux_design_harness.motion_studio import generate_motion_css


DESIGN_BOOKS_DIR = Path.home() / ".uiux_design_harness" / "design_books"


def ensure_books_dir() -> Path:
    """Ensure directory for exported design book applications exists."""
    DESIGN_BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    return DESIGN_BOOKS_DIR


def generate_design_book_html(tokens: DesignSystemTokens) -> str:
    """Compile the entire design system into an interactive, standalone single-file HTML application."""
    c = tokens.colors
    r = tokens.radius
    s = tokens.shadows
    t = tokens.typography

    # Compute contrast ratios for swatches against black & white
    swatches = [
        {"name": "Background", "token": "c.background", "hex": c.background, "role": "Base canvas background"},
        {"name": "Surface", "token": "c.surface", "hex": c.surface, "role": "Card & modal elevation"},
        {"name": "Primary Brand", "token": "c.primary", "hex": c.primary, "role": "Main CTA & active states"},
        {"name": "Accent Highlight", "token": "c.accent", "hex": c.accent, "role": "Badges & subtle highlights"},
        {"name": "Border Subtle", "token": "c.border", "hex": c.border, "role": "Structural boundaries"},
        {"name": "Text Primary", "token": "c.text_primary", "hex": c.text_primary, "role": "Headings & body copy"},
        {"name": "Success Status", "token": "c.status_success", "hex": c.status_success, "role": "Positive operations"},
        {"name": "Warning Status", "token": "c.status_warning", "hex": c.status_warning, "role": "Cautionary indicators"},
        {"name": "Error Status", "token": "c.status_error", "hex": c.status_error, "role": "Critical alerts & failures"},
    ]

    for sw in swatches:
        if sw["hex"].startswith("#"):
            sw["contrast_white"] = f"{contrast_ratio(sw['hex'], '#ffffff'):.1f}:1"
            sw["contrast_black"] = f"{contrast_ratio(sw['hex'], '#000000'):.1f}:1"
        else:
            sw["contrast_white"] = "N/A"
            sw["contrast_black"] = "N/A"

    swatch_cards_html = ""
    for sw in swatches:
        swatch_cards_html += f"""
        <div class="bg-surface border border-border rounded-xl p-4 shadow-sm flex flex-col justify-between">
          <div>
            <div class="h-16 rounded-lg border border-border/50 mb-3" style="background-color: {sw['hex']};"></div>
            <div class="font-semibold text-sm text-text-primary">{sw['name']}</div>
            <div class="text-xs text-text-muted mt-0.5">{sw['role']}</div>
          </div>
          <div class="mt-4 pt-3 border-t border-border/60 flex items-center justify-between text-xs font-mono">
            <span class="text-text-secondary">{sw['hex']}</span>
            <span class="text-text-muted">vs #fff: {sw['contrast_white']}</span>
          </div>
        </div>
        """

    # Typography Ladder
    type_ladder = [
        {"tag": "H1 Display", "token": t.h1, "sample": "Monumental Vision"},
        {"tag": "H2 Heading", "token": t.h2, "sample": "Architectural Precision"},
        {"tag": "H3 Title", "token": t.h3, "sample": "Autonomous Design Loop"},
        {"tag": "H4 Section", "token": t.h4, "sample": "Component Calibration & Harmony"},
        {"tag": "Body Large", "token": t.body_large, "sample": "Every curve and token is computed through mathematical modular scale."},
        {"tag": "Body", "token": t.body, "sample": "The quick brown fox jumps over the lazy dog. 1234567890."},
        {"tag": "Caption", "token": t.caption, "sample": "METADATA // REVISION 2.4.0 — ALL SYSTEMS NOMINAL"},
        {"tag": "Code Mono", "token": t.code, "sample": "const harness = new UIUXDesignHarness({ mode: 'elite' });"},
    ]

    type_rows_html = ""
    for item in type_ladder:
        tok = item["token"]
        type_rows_html += f"""
        <div class="py-4 border-b border-border/60 flex flex-col md:flex-row md:items-baseline justify-between gap-4">
          <div class="w-44 flex-shrink-0">
            <span class="text-xs font-mono font-semibold text-accent">{item['tag']}</span>
            <div class="text-[11px] text-text-muted font-mono mt-0.5">{tok.font_size} · line {tok.line_height}</div>
          </div>
          <div class="flex-grow text-text-primary" style="font-size: {tok.font_size}; line-height: {tok.line_height}; letter-spacing: {tok.letter_spacing}; font-weight: {tok.font_weight};">
            {item['sample']}
          </div>
        </div>
        """

    motion_css = generate_motion_css()
    textures = generate_procedural_textures(color_primary=c.primary, color_accent=c.accent, color_surface=c.surface, color_background=c.background, mode=tokens.mode)

    html_app = f"""<!DOCTYPE html>
<html lang="en" class="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{tokens.name} — Interactive Design System Book</title>
  
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,600&family=Outfit:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@400;500;700&display=swap" rel="stylesheet">
  
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lucide@latest"></script>

  <script>
    tailwind.config = {{
      darkMode: 'class',
      theme: {{
        extend: {{
          colors: {{
            bg: '{c.background}',
            surface: '{c.surface}',
            border: '{c.border}',
            primary: '{c.primary}',
            accent: '{c.accent}',
            'text-primary': '{c.text_primary}',
            'text-secondary': '{c.text_secondary}',
            'text-muted': '{c.text_muted}',
          }}
        }}
      }}
    }};
  </script>

  <style>
    {motion_css}
    
    :root {{
      --color-bg: {c.background};
      --color-surface: {c.surface};
      --color-border: {c.border};
      --color-primary: {c.primary};
      --color-accent: {c.accent};
      --color-text-primary: {c.text_primary};
      --color-text-secondary: {c.text_secondary};
      --color-text-muted: {c.text_muted};
    }}

    body {{
      background-color: var(--color-bg);
      color: var(--color-text-primary);
      font-family: {t.font_family_sans};
      min-height: 100vh;
      margin: 0;
    }}
  </style>
</head>
<body class="selection:bg-primary selection:text-white">

  <!-- Fixed Header Navigation Bar -->
  <header class="sticky top-0 z-50 bg-surface/90 backdrop-blur-md border-b border-border px-6 py-3.5 flex items-center justify-between shadow-sm">
    <div class="flex items-center gap-3">
      <div class="w-3 h-3 rounded-full bg-primary animate-pulse"></div>
      <h1 class="text-sm font-bold tracking-tight text-text-primary uppercase">{tokens.name}</h1>
      <span class="text-xs font-mono px-2 py-0.5 rounded bg-border/40 text-accent font-semibold">{tokens.archetype}</span>
    </div>

    <!-- Theme & Viewport Controls -->
    <div class="flex items-center gap-4">
      <div class="flex items-center bg-border/40 p-1 rounded-lg text-xs font-mono">
        <button onclick="setViewport('desktop')" class="px-2.5 py-1 rounded bg-surface shadow-xs font-semibold text-text-primary">Desktop</button>
        <button onclick="setViewport('tablet')" class="px-2.5 py-1 rounded text-text-muted hover:text-text-primary">Tablet</button>
        <button onclick="setViewport('mobile')" class="px-2.5 py-1 rounded text-text-muted hover:text-text-primary">Mobile</button>
      </div>

      <button onclick="toggleTheme()" class="px-3 py-1.5 rounded-lg border border-border text-xs font-medium hover:bg-border/20 transition-colors">
        Toggle Theme
      </button>
    </div>
  </header>

  <!-- Interactive Stage Container -->
  <main id="stage" class="max-w-6xl mx-auto px-6 py-10 space-y-16 transition-all duration-300">
    
    <!-- Hero Introduction -->
    <div class="space-y-3 pb-8 border-b border-border">
      <div class="text-xs font-mono text-accent uppercase tracking-widest font-semibold">DESIGN SYSTEM ARCHIVE</div>
      <h2 class="text-4xl font-bold tracking-tight text-text-primary">{tokens.name}</h2>
      <p class="text-base text-text-secondary max-w-3xl leading-relaxed">{tokens.description}</p>
    </div>

    <!-- Section 1: Color Palette Swatches -->
    <section class="space-y-6">
      <div class="flex items-center justify-between">
        <h3 class="text-xl font-bold tracking-tight text-text-primary">01 // Color Tokens & Harmonies</h3>
        <span class="text-xs text-text-muted font-mono">{len(swatches)} TOKENS VERIFIED</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
        {swatch_cards_html}
      </div>
    </section>

    <!-- Section 2: Modular Typography Ladder -->
    <section class="space-y-6">
      <div class="flex items-center justify-between">
        <h3 class="text-xl font-bold tracking-tight text-text-primary">02 // Modular Typography Ladder</h3>
        <span class="text-xs text-text-muted font-mono">OPTICAL DYNAMIC SCALE</span>
      </div>
      <div class="bg-surface border border-border rounded-2xl p-6 shadow-sm">
        {type_rows_html}
      </div>
    </section>

    <!-- Section 3: Interactive Component Gallery -->
    <section class="space-y-6">
      <div class="flex items-center justify-between">
        <h3 class="text-xl font-bold tracking-tight text-text-primary">03 // Interactive Components</h3>
        <span class="text-xs text-text-muted font-mono">TACTILE CONTROLS</span>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
        <!-- Button States -->
        <div class="bg-surface border border-border rounded-xl p-6 shadow-sm space-y-4">
          <div class="text-xs font-mono text-accent uppercase tracking-wider font-semibold">Button Variants</div>
          <div class="flex flex-wrap gap-3 items-center">
            <button class="px-5 py-2.5 bg-primary text-white font-semibold text-sm rounded-lg shadow-md hover:opacity-90 active:scale-95 transition-all">
              Primary Action
            </button>
            <button class="px-5 py-2.5 bg-border/40 text-text-primary font-medium text-sm rounded-lg border border-border hover:bg-border/60 active:scale-95 transition-all">
              Secondary
            </button>
            <button disabled class="px-5 py-2.5 bg-border/20 text-text-muted font-medium text-sm rounded-lg opacity-50 cursor-not-allowed">
              Disabled
            </button>
          </div>
        </div>

        <!-- Input & Search -->
        <div class="bg-surface border border-border rounded-xl p-6 shadow-sm space-y-4">
          <div class="text-xs font-mono text-accent uppercase tracking-wider font-semibold">Form Input</div>
          <div class="space-y-2">
            <input type="text" placeholder="Enter identifier..." class="w-full bg-bg border border-border rounded-lg px-4 py-2.5 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent transition-all" />
            <div class="text-[11px] text-text-muted font-mono">Assistive micro-hint with input validation.</div>
          </div>
        </div>
      </div>
    </section>

    <!-- Section 4: Motion & Spring Curves -->
    <section class="space-y-6">
      <div class="flex items-center justify-between">
        <h3 class="text-xl font-bold tracking-tight text-text-primary">04 // Spring Physics Playground</h3>
        <span class="text-xs text-text-muted font-mono">CALIBRATED BEZIER SPRINGS</span>
      </div>
      
      <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
        <button onclick="triggerPhysics('box-snappy')" class="p-4 bg-surface border border-border rounded-xl text-left hover:border-primary/50 transition-colors">
          <div class="text-xs font-mono text-accent font-semibold">SNAPPY</div>
          <div class="text-[11px] text-text-muted mt-1">280ms cubic-bezier</div>
          <div id="box-snappy" class="w-12 h-12 bg-primary rounded-lg mt-4 motion-snappy"></div>
        </button>

        <button onclick="triggerPhysics('box-bouncy')" class="p-4 bg-surface border border-border rounded-xl text-left hover:border-primary/50 transition-colors">
          <div class="text-xs font-mono text-accent font-semibold">BOUNCY</div>
          <div class="text-[11px] text-text-muted mt-1">350ms overshoot</div>
          <div id="box-bouncy" class="w-12 h-12 bg-accent rounded-lg mt-4 motion-bouncy"></div>
        </button>

        <button onclick="triggerPhysics('box-fluid')" class="p-4 bg-surface border border-border rounded-xl text-left hover:border-primary/50 transition-colors">
          <div class="text-xs font-mono text-accent font-semibold">FLUID</div>
          <div class="text-[11px] text-text-muted mt-1">400ms kinetic</div>
          <div id="box-fluid" class="w-12 h-12 bg-emerald-500 rounded-lg mt-4 motion-fluid"></div>
        </button>

        <button onclick="triggerPhysics('box-stiff')" class="p-4 bg-surface border border-border rounded-xl text-left hover:border-primary/50 transition-colors">
          <div class="text-xs font-mono text-accent font-semibold">STIFF</div>
          <div class="text-[11px] text-text-muted mt-1">180ms micro-spring</div>
          <div id="box-stiff" class="w-12 h-12 bg-amber-500 rounded-lg mt-4 motion-stiff"></div>
        </button>
      </div>
    </section>

  </main>

  <script>
    function toggleTheme() {{
      document.documentElement.classList.toggle('dark');
    }}

    function setViewport(mode) {{
      const stage = document.getElementById('stage');
      if (mode === 'mobile') {{
        stage.style.maxWidth = '375px';
      }} else if (mode === 'tablet') {{
        stage.style.maxWidth = '768px';
      }} else {{
        stage.style.maxWidth = '1152px';
      }}
    }}

    function triggerPhysics(id) {{
      const el = document.getElementById(id);
      el.style.transform = 'scale(1.25) rotate(8deg)';
      setTimeout(() => {{
        el.style.transform = 'scale(1) rotate(0deg)';
      }}, 350);
    }}

    if (window.lucide) {{
      lucide.createIcons();
    }}
  </script>
</body>
</html>"""
    return html_app


def export_design_book(
    tokens: Optional[DesignSystemTokens] = None,
    archetype: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate and persist an interactive, standalone single-file HTML design system application."""
    if not tokens:
        tokens = build_design_system(archetype=archetype or DesignArchetype.OBSIDIAN_LINEAR.value)

    book_html = generate_design_book_html(tokens)

    bdir = ensure_books_dir()
    timestamp = int(time.time() * 1000)
    filename = f"design_book_{tokens.archetype}_{timestamp}.html"
    out_path = bdir / filename
    out_path.write_text(book_html, encoding="utf-8")

    return {
        "success": True,
        "file_path": str(out_path),
        "file_url": f"file:///{str(out_path).replace('\\', '/')}",
        "archetype": tokens.archetype,
        "name": tokens.name,
        "html_size_bytes": len(book_html),
    }
