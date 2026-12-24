"""UI/UX Design Harness MCP Server - Official Tool Registration."""

import json
from typing import Optional, Dict, Any, List
from mcp.server.mcpserver import MCPServer

from uiux_design_harness.aesthetic_engine import (
    ARCHETYPE_DEFINITIONS,
    build_design_system,
    DesignArchetype,
    TypeScaleRatio,
)
from uiux_design_harness.token_bridge import transpile_tokens, ExportFormat
from uiux_design_harness.renderer import capture_preview
from uiux_design_harness.stress_tester import run_stress_suite
from uiux_design_harness.a11y_auditor import audit_component_ux
from uiux_design_harness.vibe_synthesizer import synthesize_vibe, blend_archetypes
from uiux_design_harness.textures import generate_procedural_textures
from uiux_design_harness.layout_patterns import get_layout_pattern, list_layout_patterns
from uiux_design_harness.state_matrix import capture_interaction_matrix
from uiux_design_harness.craft_critic import critique_visual_craft
from uiux_design_harness.vision_simulator import simulate_color_deficiencies
from uiux_design_harness.dual_theme import render_theme_duo
from uiux_design_harness.auto_repair import auto_repair_component
from uiux_design_harness.component_transpiler import transpile_component
from uiux_design_harness.motion_studio import generate_motion_system
from uiux_design_harness.design_book import export_design_book

app = MCPServer("uiux-design-harness")


@app.tool()
def uiux_list_archetypes() -> Dict[str, Any]:
    """List all curated visual design archetypes available in the aesthetic engine.

    Archetypes provide distinctive, professional visual aesthetics rather than generic AI output:
    - obsidian_linear: Precision dark mode, razor-thin borders, subtle glow accents (Linear / Raycast / Vercel style).
    - warm_editorial: Serif headings, warm paper off-whites, rich ink typography (Kinfolk / Stripe Press style).
    - neo_brutalist: 2.5px solid dark borders, hard offset drop shadows, punchy pastel accents (Gumroad / FigJam style).
    - glass_bento: Translucent frosted glass, backdrop blur, specular rim lights (Apple VisionOS / macOS style).
    - cyber_industrial: High-density technical telemetry, amber/cyan signals, monospaced layout (Bloomberg / Grafana style).
    - nordic_minimal: Scandinavian restraint, soft neutral grays, generous whitespace, focused single-accent pops.
    """
    archetypes_summary = {}
    for key, data in ARCHETYPE_DEFINITIONS.items():
        archetypes_summary[key] = {
            "name": data["name"],
            "description": data["description"],
            "mode": data["mode"],
            "fonts": data["fonts"],
            "primary_color": data["colors"]["primary"],
            "accent_color": data["colors"]["accent"],
            "background": data["colors"]["background"],
        }
    return {
        "count": len(archetypes_summary),
        "archetypes": archetypes_summary,
    }


@app.tool()
def uiux_synthesize_vibe(
    vibe_prompt: str,
    base_tone: Optional[str] = None,
    primary_seed: Optional[str] = None,
) -> Dict[str, Any]:
    """Procedurally synthesize an original, bespoke design system from any natural language mood brief.

    Allows escaping generic AI templates by generating completely unique palettes, font pairings, and tactile styling.
    Examples of vibe prompts:
    - 'Dieter Rams 1970s Braun Audio' (matte graphite, analog orange dial, tactile borders)
    - 'Midnight Bioluminescent Deep Sea Biotech' (abyssal obsidian, radiant cyan glow, deep blue surface)
    - 'Tokyo Streetwear Monochrome' (hazard yellow pop, high-contrast dark, sharp geometry)
    - 'Champagne & Obsidian Wealth Management' (metallic gold accents, deep charcoal, luxury serif)

    Args:
        vibe_prompt: Freeform aesthetic description, mood, or artistic reference.
        base_tone: Optional 'dark' or 'light' override.
        primary_seed: Optional seed hex color to incorporate.
    """
    system = synthesize_vibe(vibe_prompt=vibe_prompt, base_tone=base_tone, primary_seed=primary_seed)
    return system.model_dump(mode="json")


@app.tool()
def uiux_blend_archetypes(
    archetype_weights: Dict[str, float],
    name: str = "Bespoke Hybrid",
) -> Dict[str, Any]:
    """Mathematically interpolate between multiple design archetypes to create a one-of-a-kind hybrid.

    Example: `{"warm_editorial": 0.6, "cyber_industrial": 0.4}` creates a retro-futuristic technical manual aesthetic.

    Args:
        archetype_weights: Dictionary of archetype IDs and their float weights (e.g. {'warm_editorial': 0.7, 'obsidian_linear': 0.3}).
        name: Name for the synthesized hybrid design system.
    """
    system = blend_archetypes(archetype_weights=archetype_weights, name=name)
    return system.model_dump(mode="json")


@app.tool()
def uiux_auto_repair_component(
    html_content: str,
    archetype: Optional[str] = None,
    dark_mode: bool = True,
) -> Dict[str, Any]:
    """Autonomous self-healing engine: detects defects and automatically rewrites component markup to Elite A+ compliance.

    Automatically fixes:
    - Interactive touch targets smaller than 44x44px.
    - Missing aria-labels on icon buttons and missing alt attributes on images.
    - Flat, untextured elements by injecting spring physics and focus-visible rings.
    - Low typographic dynamic range by upgrading heading hierarchy.
    - Claustrophobic negative space by enforcing breathing room.

    Returns the repaired markup and before/after verification scores.

    Args:
        html_content: Flawed HTML component snippet to repair.
        archetype: Optional design archetype for token styling.
        dark_mode: Whether to evaluate in dark mode.
    """
    tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light") if archetype else None
    return auto_repair_component(html_content=html_content, tokens=tokens, dark_mode=dark_mode)


@app.tool()
def uiux_transpile_component(
    html_content: str,
    target_framework: str = "react",
    component_name: str = "BespokeComponent",
) -> Dict[str, Any]:
    """Transpile HTML/Tailwind component into React 19 (TSX), Vue 3 SFC, Svelte 5, or Flutter Dart.

    Frameworks:
    - 'react' / 'tsx': React 19 component with TypeScript interface, Lucide icon imports, and interactive state.
    - 'vue': Vue 3 Single File Component with `<script setup lang="ts">`.
    - 'svelte': Svelte 5 component with `$state()` runes.
    - 'flutter': Native Flutter Dart StatelessWidget using Container, Column, Row, BoxDecoration, and TextStyle.
    - 'all': Transpiles into all four frameworks simultaneously.

    Args:
        html_content: Component HTML markup.
        target_framework: 'react', 'vue', 'svelte', 'flutter', or 'all'.
        component_name: PascalCase component identifier.
    """
    return transpile_component(
        html_content=html_content,
        target_framework=target_framework,
        component_name=component_name,
    )


@app.tool()
def uiux_generate_motion_system(
    target_framework: str = "tailwind",
) -> Dict[str, Any]:
    """Generate calibrated spring physics curves (snappy, bouncy, fluid, stiff), keyframe animations, and stagger utilities.

    Returns:
    - Calibrated cubic-bezier spring curves (Raycast/Apple snappy, playful bouncy overshoot, natural fluid).
    - Tailwind configuration extension snippet.
    - Pure CSS keyframe animations (skeleton shimmer, ambient pulse glow, entry float).
    - Framer Motion variants code for React.

    Args:
        target_framework: 'tailwind', 'css', or 'framer_motion'.
    """
    return generate_motion_system(target_framework=target_framework)


@app.tool()
def uiux_export_design_book(
    archetype: Optional[str] = "obsidian_linear",
    vibe_prompt: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate an interactive, standalone single-file HTML Storybook / Design System Guide.

    Features:
    - Color swatch matrix with live computed WCAG contrast badges against white and black.
    - Modular typography ladder specimen with pangrams.
    - Interactive component gallery (buttons in all states, inputs, badges, cards).
    - Motion & spring curves playground with live interactive animation triggers.
    - Built-in Dark/Light mode toggle and responsive viewport switcher (Desktop, Tablet, Mobile).

    Args:
        archetype: Design archetype to document (e.g. 'obsidian_linear', 'warm_editorial').
        vibe_prompt: Optional freeform mood to synthesize and document.
    """
    if vibe_prompt:
        tokens = synthesize_vibe(vibe_prompt=vibe_prompt)
    else:
        tokens = build_design_system(archetype=archetype or DesignArchetype.OBSIDIAN_LINEAR.value)

    return export_design_book(tokens=tokens)


@app.tool()
def uiux_capture_interaction_matrix(
    html_content: str,
    target_selector: str = "button, a, input, [role='button']",
    archetype: Optional[str] = None,
    dark_mode: bool = True,
    viewport_width: int = 500,
    viewport_height: int = 240,
) -> Dict[str, Any]:
    """Capture micro-interaction states (Idle, Hover, Active/Pressed, Focused, Disabled) stitched into a comparative strip.

    Args:
        html_content: Component markup containing interactive buttons, inputs, or links.
        target_selector: CSS selector for the element to interact with (default: buttons and links).
        archetype: Optional design archetype for theming.
        dark_mode: Whether to capture in dark mode.
        viewport_width: Width per frame in pixels (default 500).
        viewport_height: Height per frame in pixels (default 240).
    """
    tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light") if archetype else None
    return capture_interaction_matrix(
        html_content=html_content,
        target_selector=target_selector,
        tokens=tokens,
        dark_mode=dark_mode,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
    )


@app.tool()
def uiux_critique_visual_craft(
    html_content: str,
    archetype: Optional[str] = None,
    dark_mode: bool = True,
    viewport_width: int = 1200,
    viewport_height: int = 800,
) -> Dict[str, Any]:
    """Algorithmic visual craft critic: evaluates typographic dynamic range, negative space, color entropy, and 8pt grid alignment.

    Produces an Aesthetic Craft Score (0–100), Craft Grade (Elite, Senior Craft, Competent, Generic AI-Slop),
    and actionable design-lead recommendations.

    Args:
        html_content: Component markup to critique.
        archetype: Optional design archetype.
        dark_mode: Whether to evaluate in dark mode.
        viewport_width: Viewport width for layout analysis.
        viewport_height: Viewport height for layout analysis.
    """
    tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light") if archetype else None
    return critique_visual_craft(
        html_content=html_content,
        tokens=tokens,
        dark_mode=dark_mode,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
    )


@app.tool()
def uiux_simulate_vision(
    html_content: str,
    archetype: Optional[str] = None,
    dark_mode: bool = True,
    viewport_width: int = 600,
    viewport_height: int = 400,
) -> Dict[str, Any]:
    """Render component across 4 color-deficiency conditions (Protanopia, Deuteranopia, Tritanopia, Achromatopsia).

    Stitches all 4 simulations into a 2x2 comparison grid to guarantee information legibility without relying on color alone.

    Args:
        html_content: Component markup.
        archetype: Optional design archetype.
        dark_mode: Whether to render in dark mode.
        viewport_width: Width per quadrant frame.
        viewport_height: Height per quadrant frame.
    """
    tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light") if archetype else None
    return simulate_color_deficiencies(
        html_content=html_content,
        tokens=tokens,
        dark_mode=dark_mode,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
    )


@app.tool()
def uiux_render_theme_duo(
    html_content: str,
    archetype: Optional[str] = None,
    viewport_width: int = 700,
    viewport_height: int = 500,
    custom_css: Optional[str] = None,
) -> Dict[str, Any]:
    """Render Dark Mode and Light Mode simultaneously on a split-screen canvas in one high-res snapshot.

    Args:
        html_content: Component markup.
        archetype: Optional design archetype.
        viewport_width: Width per theme pane (default 700).
        viewport_height: Height per theme pane (default 500).
        custom_css: Optional custom CSS rules.
    """
    return render_theme_duo(
        html_content=html_content,
        archetype=archetype,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        custom_css=custom_css,
    )


@app.tool()
def uiux_list_layout_patterns() -> List[Dict[str, Any]]:
    """List anti-template layout breaker skeletons (asymmetric bento, editorial split, telemetry HUD, floating dock)."""
    return list_layout_patterns()


@app.tool()
def uiux_get_layout_pattern(pattern_name: str) -> Dict[str, Any]:
    """Retrieve production-grade HTML/Tailwind skeleton for non-standard layout patterns.

    Options:
    - 'asymmetric_bento': 12-column dynamic grid with hero panel (span-8), telemetry stack (span-4), and micro-gauges.
    - 'editorial_split': 45/55 asymmetric split with high-impact literary typography anchoring live interactive controls.
    - 'telemetry_hud': Dense cockpit layout with corner bracket clip styling, monospace indicators, status pips, and sparklines.
    - 'floating_dock': Minimalist floating frosted glass island dock with grouped tool icons and command shortcuts.

    Args:
        pattern_name: One of 'asymmetric_bento', 'editorial_split', 'telemetry_hud', 'floating_dock'.
    """
    return get_layout_pattern(pattern_name=pattern_name)


@app.tool()
def uiux_generate_textures(
    texture_type: str = "grain",
    color_primary: str = "#6366f1",
    color_accent: str = "#38bdf8",
    color_surface: str = "#0f1012",
    color_background: str = "#08090a",
    mode: str = "dark",
    grain_opacity: float = 0.05,
) -> Dict[str, Any]:
    """Generate tactile micro-craft assets: procedural SVG film grain, chromatic mesh gradients, directional 1px rim lights.

    Args:
        texture_type: 'grain', 'mesh', 'dots', or 'grid'.
        color_primary: Primary brand hex color.
        color_accent: Secondary/accent hex color.
        color_surface: Surface container hex color.
        color_background: Base page background hex color.
        mode: 'dark' or 'light'.
        grain_opacity: Film grain noise opacity (default 0.05).
    """
    return generate_procedural_textures(
        texture_type=texture_type,
        color_primary=color_primary,
        color_accent=color_accent,
        color_surface=color_surface,
        color_background=color_background,
        mode=mode,
        grain_opacity=grain_opacity,
    )


@app.tool()
def uiux_generate_design_system(
    archetype: str = "obsidian_linear",
    primary_seed_color: Optional[str] = None,
    base_font_size: int = 16,
    type_scale: str = "major_third",
    mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a mathematically harmonic design system and token dictionary.

    Args:
        archetype: One of 'obsidian_linear', 'warm_editorial', 'neo_brutalist', 'glass_bento', 'cyber_industrial', 'nordic_minimal'.
        primary_seed_color: Optional hex color (e.g. '#6366f1') to derive complementary, triadic, and tint/shade harmonies.
        base_font_size: Base body font size in pixels (default 16).
        type_scale: Ratio curve ('minor_second', 'major_second', 'minor_third', 'major_third', 'perfect_fourth', 'golden_ratio').
        mode: Explicit 'light' or 'dark' override (defaults to archetype natural mode).
    """
    system = build_design_system(
        archetype=archetype,
        primary_seed_color=primary_seed_color,
        base_font_size=base_font_size,
        type_scale_ratio=type_scale,
        mode=mode,
    )
    return system.model_dump(mode="json")


@app.tool()
def uiux_export_tokens(
    tokens: Dict[str, Any],
    format: str = "all",
) -> Dict[str, Any]:
    """Transpile a design system dictionary into framework-specific token configurations.

    Args:
        tokens: DesignSystemTokens dictionary (from uiux_generate_design_system or uiux_synthesize_vibe).
        format: Target format - 'tailwind', 'css', 'flutter', 'w3c_json', or 'all'.
    """
    from uiux_design_harness.models import DesignSystemTokens
    parsed_tokens = DesignSystemTokens(**tokens)
    return transpile_tokens(parsed_tokens, target_format=format)


@app.tool()
def uiux_render_preview(
    html_content: str,
    archetype: Optional[str] = None,
    vibe_prompt: Optional[str] = None,
    texture_mode: str = "grain",
    custom_css: Optional[str] = None,
    viewport_width: int = 1200,
    viewport_height: int = 800,
    dark_mode: bool = True,
    save_file: bool = True,
) -> Dict[str, Any]:
    """Mount and render an HTML/Tailwind/CSS component in headless Chromium, capturing a Retina screenshot.

    Returns the screenshot file path and base64 data URI so agents can visually critique layout, hierarchy, and alignment.

    Args:
        html_content: HTML snippet or component markup (Tailwind classes, inline styles, Lucide icons supported).
        archetype: Optional archetype name (e.g. 'obsidian_linear', 'glass_bento').
        vibe_prompt: Optional freeform vibe description to synthesize styling on-the-fly (e.g. 'Dieter Rams Braun Audio').
        texture_mode: Visual texture overlay - 'grain', 'mesh', 'dots', 'grid', or 'none'.
        custom_css: Optional raw CSS rules to inject into preview.
        viewport_width: Viewport width in pixels (e.g. 375 for mobile, 768 for tablet, 1200 for desktop).
        viewport_height: Viewport height in pixels (default 800).
        dark_mode: Whether to enable dark mode class on root (default True).
        save_file: Whether to persist PNG screenshot to disk (default True).
    """
    if vibe_prompt:
        tokens = synthesize_vibe(vibe_prompt=vibe_prompt, base_tone="dark" if dark_mode else "light")
    elif archetype:
        tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light")
    else:
        tokens = None

    result = capture_preview(
        html_content=html_content,
        tokens=tokens,
        custom_css=custom_css,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        dark_mode=dark_mode,
        save_file=save_file,
        texture_mode=texture_mode,
    )
    return result.model_dump(mode="json")


@app.tool()
def uiux_stress_test(
    html_content: str,
    scenario: str = "all",
    archetype: Optional[str] = None,
    vibe_prompt: Optional[str] = None,
    dark_mode: bool = True,
) -> Dict[str, Any]:
    """Run an automated Chaos Stress Test suite on a component to detect edge-case layout breakages.

    Scenarios:
    - 'overflow': Injects extreme length German text, $999M currency, long names to test truncation and wrapping.
    - 'empty': Empties lists, tables, and card collections to verify empty/zero-state visual balance.
    - 'responsive': Renders across 375px (mobile), 768px (tablet), and 1280px (desktop) to detect horizontal overflow.
    - 'all': Executes all three stress scenarios.

    Args:
        html_content: HTML component snippet to test.
        scenario: One of 'overflow', 'empty', 'responsive', or 'all'.
        archetype: Optional design archetype to theme with.
        vibe_prompt: Optional vibe prompt to theme with.
        dark_mode: Whether to render in dark mode.
    """
    if vibe_prompt:
        tokens = synthesize_vibe(vibe_prompt=vibe_prompt, base_tone="dark" if dark_mode else "light")
    elif archetype:
        tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light")
    else:
        tokens = None

    results = run_stress_suite(
        html_content=html_content,
        tokens=tokens,
        scenario=scenario,
        dark_mode=dark_mode,
    )
    passed_all = all(r.passed for r in results)
    return {
        "passed_all": passed_all,
        "scenarios_count": len(results),
        "results": [r.model_dump(mode="json") for r in results],
    }


@app.tool()
def uiux_audit_accessibility(
    html_content: str,
    archetype: Optional[str] = None,
    viewport_width: int = 1200,
    viewport_height: int = 800,
    dark_mode: bool = True,
) -> Dict[str, Any]:
    """Execute automated WCAG 2.1 AA/AAA and UX heuristic evaluation on rendered DOM.

    Checks:
    - Contrast ratio of all visible text elements against background pixels (flags < 4.5:1 normal, < 3:1 large).
    - Touch target dimensions on buttons, links, inputs (flags elements smaller than 44x44px).
    - Button accessible names (flags icon-only buttons missing aria-label).
    - Image alt tags.
    - Returns a 0-100 UX Health Score and actionable remediation instructions.

    Args:
        html_content: HTML component snippet.
        archetype: Optional design archetype.
        viewport_width: Screen width for audit (default 1200).
        viewport_height: Screen height for audit (default 800).
        dark_mode: Whether to evaluate in dark mode.
    """
    tokens = build_design_system(archetype=archetype, mode="dark" if dark_mode else "light") if archetype else None
    report = audit_component_ux(
        html_content=html_content,
        tokens=tokens,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        dark_mode=dark_mode,
    )
    return report.model_dump(mode="json")


def main():
    """Main entrypoint for the UI/UX Design Harness MCP Server."""
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
