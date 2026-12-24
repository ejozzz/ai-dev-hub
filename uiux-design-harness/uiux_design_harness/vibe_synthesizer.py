"""Parametric Vibe Synthesizer: Synthesizes bespoke design systems from freeform mood briefs or style blending."""

import colorsys
import re
from typing import Dict, Any, Optional, List, Tuple

from uiux_design_harness.models import (
    DesignSystemTokens,
    ColorTokens,
    TypographyScale,
    TypographyToken,
    SpacingScale,
    RadiusScale,
    ShadowTokens,
    TypeScaleRatio,
)
from uiux_design_harness.aesthetic_engine import (
    ARCHETYPE_DEFINITIONS,
    hex_to_rgb,
    rgb_to_hex,
    compute_typography_scale,
    compute_spacing_scale,
    generate_color_harmonies,
)

# Vibe Preset Palettes for Semantic Mapping
VIBE_SIGNATURES = {
    "braun_audio": {
        "name": "Dieter Rams Audio",
        "mode": "light",
        "colors": {
            "background": "#ecebe4",
            "surface": "#f7f6f0",
            "surface_hover": "#e3e1d8",
            "border": "#c9c7be",
            "border_subtle": "#dedcd3",
            "primary": "#d9531e",         # Iconic Braun orange dial
            "primary_hover": "#b83f12",
            "primary_foreground": "#ffffff",
            "secondary": "#2b2a28",       # Matte graphite knob
            "secondary_foreground": "#f7f6f0",
            "accent": "#4a777a",          # Muted slate teal
            "muted": "#dedcd3",
            "text_primary": "#1a1918",
            "text_secondary": "#57554f",
            "text_muted": "#8a867c",
            "glow": "rgba(217, 83, 30, 0.2)",
            "status_success": "#2e7d32",
            "status_warning": "#d9531e",
            "status_error": "#c62828",
        },
        "fonts": {"sans": "'Inter', sans-serif", "serif": "'Newsreader', serif", "mono": "'JetBrains Mono', monospace"},
        "radius": RadiusScale(none="0px", sm="2px", md="4px", lg="6px", xl="8px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 1px 2px rgba(0,0,0,0.06)",
            md="0 3px 8px rgba(0,0,0,0.08), inset 0 1px 0 rgba(255,255,255,0.7)",
            lg="0 8px 20px rgba(0,0,0,0.1)",
            glow="0 0 12px rgba(217, 83, 30, 0.25)",
        ),
    },
    "bioluminescent_deep": {
        "name": "Bioluminescent Deep Sea",
        "mode": "dark",
        "colors": {
            "background": "#030710",
            "surface": "#07111e",
            "surface_hover": "#0c1d32",
            "border": "#132a45",
            "border_subtle": "#0c1d32",
            "primary": "#00f0ff",         # Radiant cyan bioluminescence
            "primary_hover": "#00c4d4",
            "primary_foreground": "#030710",
            "secondary": "#0d2b45",
            "secondary_foreground": "#b5e5ff",
            "accent": "#8a2be2",          # Abyssal electric violet
            "muted": "#061322",
            "text_primary": "#e1f5fe",
            "text_secondary": "#81d4fa",
            "text_muted": "#3a6b88",
            "glow": "rgba(0, 240, 255, 0.4)",
            "status_success": "#00e676",
            "status_warning": "#ffab00",
            "status_error": "#ff1744",
        },
        "fonts": {"sans": "'Outfit', sans-serif", "serif": "'Newsreader', serif", "mono": "'JetBrains Mono', monospace"},
        "radius": RadiusScale(none="0px", sm="6px", md="12px", lg="18px", xl="24px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 2px 6px rgba(0,0,0,0.8)",
            md="0 8px 24px -4px rgba(0,0,0,0.9), 0 0 16px -2px rgba(0, 240, 255, 0.2)",
            lg="0 16px 40px rgba(0,0,0,0.95), 0 0 32px rgba(0, 240, 255, 0.3)",
            glow="0 0 28px rgba(0, 240, 255, 0.45)",
            border_glow="0 0 12px rgba(0, 240, 255, 0.35)",
        ),
    },
    "tokyo_streetwear": {
        "name": "Tokyo Streetwear Monochrome",
        "mode": "dark",
        "colors": {
            "background": "#0a0a0a",
            "surface": "#141414",
            "surface_hover": "#1e1e1e",
            "border": "#282828",
            "border_subtle": "#1a1a1a",
            "primary": "#facc15",         # Hazard yellow accent
            "primary_hover": "#eab308",
            "primary_foreground": "#0a0a0a",
            "secondary": "#222222",
            "secondary_foreground": "#f5f5f5",
            "accent": "#ff0055",          # Shibuya cyber magenta
            "muted": "#121212",
            "text_primary": "#fafafa",
            "text_secondary": "#a3a3a3",
            "text_muted": "#525252",
            "glow": "rgba(250, 204, 21, 0.3)",
            "status_success": "#22c55e",
            "status_warning": "#facc15",
            "status_error": "#ff0055",
        },
        "fonts": {"sans": "'Syne', 'Space Grotesk', sans-serif", "serif": "'Newsreader', serif", "mono": "'Space Mono', monospace"},
        "radius": RadiusScale(none="0px", sm="0px", md="2px", lg="4px", xl="8px", full="9999px"),
        "shadows": ShadowTokens(
            sm="2px 2px 0px #282828",
            md="4px 4px 0px #282828",
            lg="8px 8px 0px #282828",
            glow="0 0 20px rgba(250, 204, 21, 0.35)",
        ),
    },
    "champagne_fintech": {
        "name": "Champagne & Obsidian Luxury",
        "mode": "dark",
        "colors": {
            "background": "#0b0c0e",
            "surface": "#121418",
            "surface_hover": "#1a1c22",
            "border": "#28251e",
            "border_subtle": "#1c1b17",
            "primary": "#d4af37",         # Champagne metallic gold
            "primary_hover": "#b8972c",
            "primary_foreground": "#0b0c0e",
            "secondary": "#1d1f26",
            "secondary_foreground": "#e6e2d8",
            "accent": "#e5c158",
            "muted": "#0f1115",
            "text_primary": "#f5f3ef",
            "text_secondary": "#a8a29e",
            "text_muted": "#635e59",
            "glow": "rgba(212, 175, 55, 0.25)",
            "status_success": "#10b981",
            "status_warning": "#f59e0b",
            "status_error": "#ef4444",
        },
        "fonts": {"sans": "'Plus Jakarta Sans', sans-serif", "serif": "'Newsreader', serif", "mono": "'JetBrains Mono', monospace"},
        "radius": RadiusScale(none="0px", sm="4px", md="8px", lg="12px", xl="16px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 1px 3px rgba(0,0,0,0.5)",
            md="0 4px 14px rgba(0,0,0,0.6), inset 0 1px 0 rgba(212, 175, 55, 0.15)",
            lg="0 12px 30px rgba(0,0,0,0.8), inset 0 1px 0 rgba(212, 175, 55, 0.25)",
            glow="0 0 24px rgba(212, 175, 55, 0.2)",
        ),
    },
}


def interpolate_hex_colors(hex1: str, hex2: str, weight: float = 0.5) -> str:
    """Linearly interpolate between two hex colors in RGB space."""
    r1, g1, b1 = hex_to_rgb(hex1)
    r2, g2, b2 = hex_to_rgb(hex2)
    w = max(0.0, min(1.0, weight))
    r = round(r1 * (1 - w) + r2 * w)
    g = round(g1 * (1 - w) + g2 * w)
    b = round(b1 * (1 - w) + b2 * w)
    return rgb_to_hex(r, g, b)


def blend_archetypes(
    archetype_weights: Dict[str, float],
    name: str = "Bespoke Hybrid",
) -> DesignSystemTokens:
    """Blend multiple archetypes mathematically into a completely unique hybrid system."""
    total_w = sum(archetype_weights.values())
    norm_weights = {k: v / total_w for k, v in archetype_weights.items()}

    # Pick dominant archetype for structural base
    dominant_key = max(norm_weights, key=norm_weights.get)
    dom_def = ARCHETYPE_DEFINITIONS.get(dominant_key, ARCHETYPE_DEFINITIONS["obsidian_linear"])

    # Interpolate colors
    blended_colors = dict(dom_def["colors"])
    for color_key in ["background", "surface", "border", "primary", "accent", "text_primary"]:
        running_rgb = [0.0, 0.0, 0.0]
        for arch_key, w in norm_weights.items():
            arch_def = ARCHETYPE_DEFINITIONS.get(arch_key, dom_def)
            arch_hex = arch_def["colors"].get(color_key, dom_def["colors"][color_key])
            if arch_hex.startswith("#"):
                r, g, b = hex_to_rgb(arch_hex)
                running_rgb[0] += r * w
                running_rgb[1] += g * w
                running_rgb[2] += b * w
        if running_rgb != [0.0, 0.0, 0.0]:
            blended_colors[color_key] = rgb_to_hex(running_rgb[0], running_rgb[1], running_rgb[2])

    blended_colors["surface_hover"] = interpolate_hex_colors(blended_colors["surface"], blended_colors["primary"], 0.08)
    blended_colors["border_subtle"] = interpolate_hex_colors(blended_colors["background"], blended_colors["border"], 0.5)

    color_tokens = ColorTokens(**blended_colors)

    typography = compute_typography_scale(
        ratio_name=dom_def.get("type_scale", TypeScaleRatio.MAJOR_THIRD.value),
        base_font_size=16,
        sans_font=dom_def["fonts"]["sans"],
        serif_font=dom_def["fonts"]["serif"],
        mono_font=dom_def["fonts"]["mono"],
    )

    return DesignSystemTokens(
        archetype=f"hybrid_{dominant_key}",
        mode=dom_def["mode"],
        name=name,
        description=f"Algorithmic blend of {', '.join([f'{int(w*100)}% {k}' for k, w in norm_weights.items()])}",
        colors=color_tokens,
        typography=typography,
        spacing=compute_spacing_scale(4),
        radius=dom_def["radius"],
        shadows=dom_def["shadows"],
        custom_classes=dom_def.get("custom_classes", {}),
    )


def synthesize_vibe(
    vibe_prompt: str,
    base_tone: Optional[str] = None,
    primary_seed: Optional[str] = None,
) -> DesignSystemTokens:
    """Synthesize an original, bespoke design system from freeform natural language mood."""
    p_lower = vibe_prompt.lower()

    # 1. Match semantic vibe signatures if present
    selected_sig = None
    if any(k in p_lower for k in ["braun", "dieter", "audio", "ram", "analog hifi"]):
        selected_sig = VIBE_SIGNATURES["braun_audio"]
    elif any(k in p_lower for k in ["bioluminescent", "deep sea", "marine", "abyss", "biotech"]):
        selected_sig = VIBE_SIGNATURES["bioluminescent_deep"]
    elif any(k in p_lower for k in ["tokyo", "streetwear", "shibuya", "hazard", "brutalist dark"]):
        selected_sig = VIBE_SIGNATURES["tokyo_streetwear"]
    elif any(k in p_lower for k in ["champagne", "gold", "luxury", "wealth", "fintech prestige"]):
        selected_sig = VIBE_SIGNATURES["champagne_fintech"]

    if selected_sig:
        colors_dict = dict(selected_sig["colors"])
        if primary_seed:
            harmonies = generate_color_harmonies(primary_seed)
            colors_dict["primary"] = harmonies["seed"]
            colors_dict["accent"] = harmonies["complementary"]

        color_tokens = ColorTokens(**colors_dict)
        typography = compute_typography_scale(
            sans_font=selected_sig["fonts"]["sans"],
            serif_font=selected_sig["fonts"]["serif"],
            mono_font=selected_sig["fonts"]["mono"],
        )

        return DesignSystemTokens(
            archetype=f"vibe_{vibe_prompt[:16].replace(' ', '_').lower()}",
            mode=base_tone or selected_sig["mode"],
            name=f"Vibe: {vibe_prompt.title()}",
            description=f"Procedurally synthesized aesthetic for '{vibe_prompt}'.",
            colors=color_tokens,
            typography=typography,
            spacing=compute_spacing_scale(4),
            radius=selected_sig["radius"],
            shadows=selected_sig["shadows"],
            custom_classes={},
        )

    # 2. Dynamic Semantic Parsing
    is_dark = True
    if base_tone:
        is_dark = (base_tone.lower() == "dark")
    elif any(w in p_lower for w in ["light", "white", "paper", "cream", "editorial", "sunny"]):
        is_dark = False

    # Temperature & Hue derivation
    if any(w in p_lower for w in ["warm", "amber", "orange", "terracotta", "coffee", "wood", "retro"]):
        seed_hex = "#d97706" if is_dark else "#c2410c"
    elif any(w in p_lower for w in ["emerald", "forest", "nature", "mint", "green"]):
        seed_hex = "#10b981" if is_dark else "#059669"
    elif any(w in p_lower for w in ["violet", "purple", "neon", "cyber", "magic"]):
        seed_hex = "#8b5cf6" if is_dark else "#7c3aed"
    elif any(w in p_lower for w in ["cyan", "teal", "ice", "water", "arctic"]):
        seed_hex = "#06b6d4" if is_dark else "#0891b2"
    elif any(w in p_lower for w in ["rose", "pink", "crimson", "coral", "ruby"]):
        seed_hex = "#f43f5e" if is_dark else "#e11d48"
    else:
        seed_hex = primary_seed or ("#6366f1" if is_dark else "#2563eb")

    harmonies = generate_color_harmonies(seed_hex)

    if is_dark:
        bg = "#090a0d"
        surface = "#111318"
        border = "#1f232b"
        text_p = "#f8fafc"
        text_s = "#94a3b8"
        text_m = "#64748b"
        shadow_base = "rgba(0, 0, 0, 0.7)"
    else:
        bg = "#f9f8f6"
        surface = "#ffffff"
        border = "#e5e2da"
        text_p = "#18181b"
        text_s = "#52525b"
        text_m = "#71717a"
        shadow_base = "rgba(0, 0, 0, 0.05)"

    colors = ColorTokens(
        background=bg,
        surface=surface,
        surface_hover=interpolate_hex_colors(surface, seed_hex, 0.08),
        border=border,
        border_subtle=interpolate_hex_colors(bg, border, 0.5),
        primary=seed_hex,
        primary_hover=harmonies["shade_dark"] if not is_dark else harmonies["tint_light"],
        primary_foreground="#ffffff" if is_dark else "#ffffff",
        secondary=interpolate_hex_colors(surface, border, 0.5),
        secondary_foreground=text_p,
        accent=harmonies["complementary"],
        muted=bg,
        text_primary=text_p,
        text_secondary=text_s,
        text_muted=text_m,
        glow=f"rgba({hex_to_rgb(seed_hex)[0]}, {hex_to_rgb(seed_hex)[1]}, {hex_to_rgb(seed_hex)[2]}, 0.3)",
        status_success="#10b981",
        status_warning="#f59e0b",
        status_error="#ef4444",
    )

    # Font pairing based on density / vibe
    if any(w in p_lower for w in ["editorial", "luxury", "literary", "fashion"]):
        sans = "'Inter', sans-serif"
        serif = "'Newsreader', 'Fraunces', serif"
        mono = "'JetBrains Mono', monospace"
        radius = RadiusScale(none="0px", sm="2px", md="4px", lg="6px", xl="8px", full="9999px")
    elif any(w in p_lower for w in ["brutalist", "bold", "poster", "tactile"]):
        sans = "'Space Grotesk', 'Syne', sans-serif"
        serif = "'Newsreader', serif"
        mono = "'Space Mono', monospace"
        radius = RadiusScale(none="0px", sm="0px", md="2px", lg="4px", xl="6px", full="9999px")
    else:
        sans = "'Plus Jakarta Sans', 'Outfit', sans-serif"
        serif = "'Newsreader', serif"
        mono = "'JetBrains Mono', monospace"
        radius = RadiusScale(none="0px", sm="6px", md="10px", lg="16px", xl="20px", full="9999px")

    typography = compute_typography_scale(
        sans_font=sans,
        serif_font=serif,
        mono_font=mono,
    )

    shadows = ShadowTokens(
        sm=f"0 1px 3px {shadow_base}",
        md=f"0 4px 16px -2px {shadow_base}",
        lg=f"0 12px 32px -4px {shadow_base}",
        glow=f"0 0 24px rgba({hex_to_rgb(seed_hex)[0]}, {hex_to_rgb(seed_hex)[1]}, {hex_to_rgb(seed_hex)[2]}, 0.25)",
    )

    return DesignSystemTokens(
        archetype=f"vibe_{re.sub(r'[^a-z0-9]+', '_', p_lower)[:20]}",
        mode="dark" if is_dark else "light",
        name=f"Vibe: {vibe_prompt.title()}",
        description=f"Procedurally synthesized aesthetic for '{vibe_prompt}'.",
        colors=colors,
        typography=typography,
        spacing=compute_spacing_scale(4),
        radius=radius,
        shadows=shadows,
        custom_classes={},
    )
