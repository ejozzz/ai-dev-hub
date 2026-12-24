"""Aesthetic Engine: Curated design archetypes, modular typography scales, and color theory harmony."""

import colorsys
import math
from typing import Dict, Optional, Tuple, Any

from uiux_design_harness.models import (
    DesignArchetype,
    TypeScaleRatio,
    ColorTokens,
    TypographyScale,
    TypographyToken,
    SpacingScale,
    RadiusScale,
    ShadowTokens,
    DesignSystemTokens,
)

RATIO_MAP: Dict[str, float] = {
    TypeScaleRatio.MINOR_SECOND.value: 1.067,
    TypeScaleRatio.MAJOR_SECOND.value: 1.125,
    TypeScaleRatio.MINOR_THIRD.value: 1.200,
    TypeScaleRatio.MAJOR_THIRD.value: 1.250,
    TypeScaleRatio.PERFECT_FOURTH.value: 1.333,
    TypeScaleRatio.GOLDEN_RATIO.value: 1.618,
}


def hex_to_rgb(hex_code: str) -> Tuple[int, int, int]:
    """Parse #RGB, #RRGGBB, or #RRGGBBAA hex color to (R, G, B) 0-255."""
    clean = hex_code.strip().lstrip("#")
    if len(clean) == 3:
        clean = "".join([c * 2 for c in clean])
    elif len(clean) == 8:
        clean = clean[:6]
    elif len(clean) != 6:
        return (128, 128, 128)
    return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Format RGB integers to standard #RRGGBB hex string."""
    return f"#{max(0, min(255, int(r))):02x}{max(0, min(255, int(g))):02x}{max(0, min(255, int(b))):02x}"


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    """Calculate WCAG 2.1 relative luminance for an RGB tuple."""
    def channel_lum(val: float) -> float:
        val = val / 255.0
        return val / 12.92 if val <= 0.03928 else math.pow((val + 0.055) / 1.055, 2.4)

    r, g, b = rgb
    return 0.2126 * channel_lum(r) + 0.7152 * channel_lum(g) + 0.0722 * channel_lum(b)


def contrast_ratio(color_a: str, color_b: str) -> float:
    """Compute WCAG contrast ratio (1.0 to 21.0) between two hex colors."""
    lum1 = relative_luminance(hex_to_rgb(color_a))
    lum2 = relative_luminance(hex_to_rgb(color_b))
    lighter = max(lum1, lum2)
    darker = min(lum1, lum2)
    return (lighter + 0.05) / (darker + 0.05)


def generate_color_harmonies(seed_hex: str) -> Dict[str, str]:
    """Generate complementary, triadic, and analogous colors using HSL color wheel."""
    r, g, b = hex_to_rgb(seed_hex)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)

    def hls_to_hex(hue: float, lum: float, sat: float) -> str:
        hue = hue % 1.0
        rgb = colorsys.hls_to_rgb(hue, max(0.0, min(1.0, lum)), max(0.0, min(1.0, sat)))
        return rgb_to_hex(rgb[0] * 255, rgb[1] * 255, rgb[2] * 255)

    return {
        "seed": seed_hex,
        "complementary": hls_to_hex(h + 0.5, l, s),
        "analogous_1": hls_to_hex(h + 0.083, l, s),  # +30 deg
        "analogous_2": hls_to_hex(h - 0.083, l, s),  # -30 deg
        "triadic_1": hls_to_hex(h + 0.333, l, s),    # +120 deg
        "triadic_2": hls_to_hex(h + 0.666, l, s),    # +240 deg
        "split_comp_1": hls_to_hex(h + 0.416, l, s), # +150 deg
        "split_comp_2": hls_to_hex(h + 0.583, l, s), # +210 deg
        "tint_light": hls_to_hex(h, min(0.95, l + 0.35), max(0.2, s - 0.2)),
        "shade_dark": hls_to_hex(h, max(0.08, l - 0.35), min(1.0, s + 0.1)),
    }


def compute_typography_scale(
    ratio_name: str = TypeScaleRatio.MAJOR_THIRD.value,
    base_font_size: int = 16,
    sans_font: str = "'Inter', -apple-system, sans-serif",
    serif_font: str = "'Newsreader', Georgia, serif",
    mono_font: str = "'JetBrains Mono', monospace",
) -> TypographyScale:
    """Generate mathematically consistent modular typography scale."""
    ratio = RATIO_MAP.get(ratio_name, 1.250)

    # Modular step calculations
    sz_caption = round(base_font_size / ratio)
    sz_body = base_font_size
    sz_body_large = round(base_font_size * math.sqrt(ratio))
    sz_h4 = round(base_font_size * ratio)
    sz_h3 = round(base_font_size * (ratio ** 2))
    sz_h2 = round(base_font_size * (ratio ** 3))
    sz_h1 = round(base_font_size * (ratio ** 4))

    return TypographyScale(
        font_family_sans=sans_font,
        font_family_serif=serif_font,
        font_family_mono=mono_font,
        h1=TypographyToken(
            font_size=f"{sz_h1}px",
            line_height="1.1",
            letter_spacing="-0.035em",
            font_weight="700",
        ),
        h2=TypographyToken(
            font_size=f"{sz_h2}px",
            line_height="1.15",
            letter_spacing="-0.025em",
            font_weight="650",
        ),
        h3=TypographyToken(
            font_size=f"{sz_h3}px",
            line_height="1.25",
            letter_spacing="-0.015em",
            font_weight="600",
        ),
        h4=TypographyToken(
            font_size=f"{sz_h4}px",
            line_height="1.35",
            letter_spacing="-0.01em",
            font_weight="600",
        ),
        body_large=TypographyToken(
            font_size=f"{sz_body_large}px",
            line_height="1.5",
            letter_spacing="-0.005em",
            font_weight="400",
        ),
        body=TypographyToken(
            font_size=f"{sz_body}px",
            line_height="1.6",
            letter_spacing="0em",
            font_weight="400",
        ),
        caption=TypographyToken(
            font_size=f"{sz_caption}px",
            line_height="1.4",
            letter_spacing="0.015em",
            font_weight="450",
        ),
        code=TypographyToken(
            font_size=f"{max(12, sz_caption + 1)}px",
            line_height="1.5",
            letter_spacing="-0.01em",
            font_weight="400",
        ),
    )


def compute_spacing_scale(base_unit: int = 4) -> SpacingScale:
    """Generate proportional spacing scale (4px base grid)."""
    multipliers = [1, 2, 3, 4, 6, 8, 10, 12, 16, 20, 24, 32, 48, 64]
    scale_dict = {str(m): f"{m * base_unit}px" for m in multipliers}
    return SpacingScale(unit="px", scale=scale_dict)


# Predefined Curated Archetypes
ARCHETYPE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    DesignArchetype.OBSIDIAN_LINEAR.value: {
        "name": "Obsidian Linear",
        "description": "Ultra-precise dark design inspired by Linear, Raycast, and Vercel. Razor-thin luminous borders, micro-glows, precision typography, and obsidian backgrounds.",
        "mode": "dark",
        "fonts": {
            "sans": "'Plus Jakarta Sans', 'Inter', -apple-system, sans-serif",
            "serif": "'Newsreader', Georgia, serif",
            "mono": "'JetBrains Mono', monospace",
        },
        "type_scale": TypeScaleRatio.MAJOR_THIRD.value,
        "colors": {
            "background": "#08090a",
            "surface": "#0f1012",
            "surface_hover": "#17181c",
            "border": "#232529",
            "border_subtle": "#16171a",
            "primary": "#6366f1",
            "primary_hover": "#4f46e5",
            "primary_foreground": "#ffffff",
            "secondary": "#1e2025",
            "secondary_foreground": "#e2e8f0",
            "accent": "#38bdf8",
            "muted": "#121316",
            "text_primary": "#f8fafc",
            "text_secondary": "#94a3b8",
            "text_muted": "#64748b",
            "glow": "rgba(99, 102, 241, 0.25)",
            "status_success": "#10b981",
            "status_warning": "#f59e0b",
            "status_error": "#ef4444",
        },
        "radius": RadiusScale(none="0px", sm="4px", md="8px", lg="12px", xl="16px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 1px 2px 0 rgba(0, 0, 0, 0.4)",
            md="0 4px 12px -2px rgba(0, 0, 0, 0.6), 0 0 0 1px rgba(255, 255, 255, 0.04)",
            lg="0 12px 28px -4px rgba(0, 0, 0, 0.8), 0 0 0 1px rgba(255, 255, 255, 0.08)",
            glow="0 0 24px -4px rgba(99, 102, 241, 0.35)",
            border_glow="0 0 0 1px rgba(99, 102, 241, 0.5), 0 0 16px -2px rgba(99, 102, 241, 0.3)",
        ),
        "custom_classes": {
            "card": "bg-[#0f1012] border border-[#232529] rounded-lg shadow-md hover:border-[#383b42] transition-colors",
            "button_primary": "bg-[#6366f1] hover:bg-[#4f46e5] text-white px-4 py-2 rounded-md font-medium text-sm transition-all shadow-[0_0_12px_rgba(99,102,241,0.25)]",
            "badge": "inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-[#1e2025] text-[#38bdf8] border border-[#232529]",
            "input": "bg-[#08090a] border border-[#232529] rounded-md px-3 py-2 text-sm text-[#f8fafc] focus:outline-none focus:border-[#6366f1] focus:ring-1 focus:ring-[#6366f1]",
        },
    },
    DesignArchetype.WARM_EDITORIAL.value: {
        "name": "Warm Editorial",
        "description": "Refined typographic mastery inspired by Kinfolk, Stripe Press, and high-end print. Creamy warm paper tones, rich ink typography, serif headings, and generous literary whitespace.",
        "mode": "light",
        "fonts": {
            "sans": "'Inter', -apple-system, sans-serif",
            "serif": "'Newsreader', 'Fraunces', Georgia, serif",
            "mono": "'JetBrains Mono', monospace",
        },
        "type_scale": TypeScaleRatio.PERFECT_FOURTH.value,
        "colors": {
            "background": "#faf8f5",
            "surface": "#ffffff",
            "surface_hover": "#f5f2ec",
            "border": "#e8e3d8",
            "border_subtle": "#f2eee5",
            "primary": "#1c1917",
            "primary_hover": "#292524",
            "primary_foreground": "#fafaf9",
            "secondary": "#f0ebe1",
            "secondary_foreground": "#44403c",
            "accent": "#c2410c",
            "muted": "#f5f0e6",
            "text_primary": "#1c1917",
            "text_secondary": "#57534e",
            "text_muted": "#78716c",
            "glow": "rgba(194, 65, 12, 0.15)",
            "status_success": "#15803d",
            "status_warning": "#b45309",
            "status_error": "#b91c1c",
        },
        "radius": RadiusScale(none="0px", sm="2px", md="4px", lg="6px", xl="8px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 1px 2px rgba(28, 25, 23, 0.04)",
            md="0 4px 10px -2px rgba(28, 25, 23, 0.06), 0 0 0 1px rgba(28, 25, 23, 0.03)",
            lg="0 12px 24px -4px rgba(28, 25, 23, 0.08)",
            glow="0 0 20px rgba(194, 65, 12, 0.12)",
        ),
        "custom_classes": {
            "card": "bg-white border border-[#e8e3d8] rounded-[4px] p-6 shadow-sm",
            "button_primary": "bg-[#1c1917] hover:bg-[#292524] text-[#fafaf9] px-5 py-2.5 rounded-[4px] font-medium text-sm tracking-wide transition-colors",
            "badge": "inline-flex items-center px-2.5 py-0.5 rounded-[2px] text-xs font-serif font-medium bg-[#f0ebe1] text-[#c2410c] border border-[#e8e3d8]",
            "input": "bg-white border border-[#e8e3d8] rounded-[4px] px-3 py-2 text-sm text-[#1c1917] focus:outline-none focus:border-[#c2410c] focus:ring-1 focus:ring-[#c2410c]",
        },
    },
    DesignArchetype.NEO_BRUTALIST.value: {
        "name": "Neo-Brutalist",
        "description": "High-energy tactile pop brutalism inspired by Gumroad and Figma FigJam. Bold 2.5px solid dark borders, hard offset drop shadows, vibrant high-contrast accents, and expressive character.",
        "mode": "light",
        "fonts": {
            "sans": "'Space Grotesk', 'Syne', sans-serif",
            "serif": "'Newsreader', serif",
            "mono": "'Space Mono', monospace",
        },
        "type_scale": TypeScaleRatio.GOLDEN_RATIO.value,
        "colors": {
            "background": "#fef9c3",
            "surface": "#ffffff",
            "surface_hover": "#fef08a",
            "border": "#0f172a",
            "border_subtle": "#334155",
            "primary": "#a855f7",
            "primary_hover": "#9333ea",
            "primary_foreground": "#ffffff",
            "secondary": "#38bdf8",
            "secondary_foreground": "#0f172a",
            "accent": "#f43f5e",
            "muted": "#f1f5f9",
            "text_primary": "#0f172a",
            "text_secondary": "#334155",
            "text_muted": "#64748b",
            "glow": "rgba(168, 85, 247, 0.4)",
            "status_success": "#22c55e",
            "status_warning": "#f59e0b",
            "status_error": "#ef4444",
        },
        "radius": RadiusScale(none="0px", sm="0px", md="4px", lg="8px", xl="12px", full="9999px"),
        "shadows": ShadowTokens(
            sm="2px 2px 0px #0f172a",
            md="4px 4px 0px #0f172a",
            lg="8px 8px 0px #0f172a",
            glow="4px 4px 0px #a855f7",
        ),
        "custom_classes": {
            "card": "bg-white border-[2.5px] border-[#0f172a] shadow-[4px_4px_0px_#0f172a] rounded-md p-5",
            "button_primary": "bg-[#a855f7] hover:bg-[#9333ea] text-white border-[2px] border-[#0f172a] shadow-[3px_3px_0px_#0f172a] active:translate-x-[2px] active:translate-y-[2px] active:shadow-[1px_1px_0px_#0f172a] px-4 py-2 font-bold text-sm transition-all",
            "badge": "inline-flex items-center px-2 py-0.5 border-[1.5px] border-[#0f172a] bg-[#38bdf8] text-[#0f172a] shadow-[1.5px_1.5px_0px_#0f172a] text-xs font-bold rounded-sm",
            "input": "bg-white border-[2px] border-[#0f172a] shadow-[2px_2px_0px_#0f172a] px-3 py-2 text-sm text-[#0f172a] font-medium focus:outline-none focus:bg-[#fef9c3]",
        },
    },
    DesignArchetype.GLASS_BENTO.value: {
        "name": "Glass Bento",
        "description": "Sophisticated frosted glass and bento-grid layout inspired by macOS Sonoma and Apple VisionOS. Translucent backdrop blurs, specular rim lights, subtle specular highlights, and dimensional depth.",
        "mode": "dark",
        "fonts": {
            "sans": "'Outfit', 'Plus Jakarta Sans', sans-serif",
            "serif": "'Newsreader', serif",
            "mono": "'JetBrains Mono', monospace",
        },
        "type_scale": TypeScaleRatio.MAJOR_THIRD.value,
        "colors": {
            "background": "#030712",
            "surface": "rgba(255, 255, 255, 0.04)",
            "surface_hover": "rgba(255, 255, 255, 0.08)",
            "border": "rgba(255, 255, 255, 0.12)",
            "border_subtle": "rgba(255, 255, 255, 0.06)",
            "primary": "#38bdf8",
            "primary_hover": "#0ea5e9",
            "primary_foreground": "#030712",
            "secondary": "rgba(255, 255, 255, 0.08)",
            "secondary_foreground": "#f8fafc",
            "accent": "#c084fc",
            "muted": "rgba(255, 255, 255, 0.02)",
            "text_primary": "#f8fafc",
            "text_secondary": "#cbd5e1",
            "text_muted": "#64748b",
            "glow": "rgba(56, 189, 248, 0.3)",
            "status_success": "#34d399",
            "status_warning": "#fbbf24",
            "status_error": "#f87171",
        },
        "radius": RadiusScale(none="0px", sm="8px", md="14px", lg="20px", xl="24px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 2px 8px rgba(0, 0, 0, 0.3)",
            md="0 8px 32px 0 rgba(0, 0, 0, 0.37), inset 0 0 0 1px rgba(255, 255, 255, 0.1)",
            lg="0 16px 48px -8px rgba(0, 0, 0, 0.6), inset 0 1px 0 rgba(255, 255, 255, 0.2)",
            glow="0 0 32px rgba(56, 189, 248, 0.25)",
        ),
        "custom_classes": {
            "card": "bg-white/[0.04] backdrop-blur-xl border border-white/[0.12] rounded-2xl p-6 shadow-2xl hover:border-white/[0.22] transition-all",
            "button_primary": "bg-[#38bdf8] hover:bg-[#0ea5e9] text-[#030712] font-semibold px-5 py-2.5 rounded-xl text-sm transition-all shadow-[0_0_20px_rgba(56,189,248,0.35)]",
            "badge": "inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-white/[0.08] backdrop-blur-md text-[#38bdf8] border border-white/[0.15]",
            "input": "bg-white/[0.03] backdrop-blur-md border border-white/[0.1] rounded-xl px-4 py-2.5 text-sm text-white placeholder-slate-400 focus:outline-none focus:border-[#38bdf8]",
        },
    },
    DesignArchetype.CYBER_INDUSTRIAL.value: {
        "name": "Cyber Industrial",
        "description": "High-density technical telemetry inspired by industrial control panels, Bloomberg terminals, and mission control systems. Monospaced clarity, amber/cyan signals, compact rhythm.",
        "mode": "dark",
        "fonts": {
            "sans": "'JetBrains Mono', 'Space Mono', monospace",
            "serif": "'Newsreader', serif",
            "mono": "'JetBrains Mono', monospace",
        },
        "type_scale": TypeScaleRatio.MINOR_THIRD.value,
        "colors": {
            "background": "#050608",
            "surface": "#0c0e12",
            "surface_hover": "#14171d",
            "border": "#21262d",
            "border_subtle": "#161b22",
            "primary": "#f59e0b",
            "primary_hover": "#d97706",
            "primary_foreground": "#050608",
            "secondary": "#1a1f26",
            "secondary_foreground": "#e6edf3",
            "accent": "#06b6d4",
            "muted": "#090b0e",
            "text_primary": "#f0f6fc",
            "text_secondary": "#8b949e",
            "text_muted": "#484f58",
            "glow": "rgba(245, 158, 11, 0.3)",
            "status_success": "#2ea043",
            "status_warning": "#f59e0b",
            "status_error": "#da3633",
        },
        "radius": RadiusScale(none="0px", sm="2px", md="3px", lg="4px", xl="6px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 1px 2px rgba(0, 0, 0, 0.8)",
            md="0 2px 6px rgba(0, 0, 0, 0.9), inset 0 1px 0 rgba(255, 255, 255, 0.03)",
            lg="0 8px 16px rgba(0, 0, 0, 0.95)",
            glow="0 0 16px rgba(245, 158, 11, 0.25)",
        ),
        "custom_classes": {
            "card": "bg-[#0c0e12] border border-[#21262d] rounded-[3px] p-4 font-mono",
            "button_primary": "bg-[#f59e0b] hover:bg-[#d97706] text-[#050608] px-3 py-1.5 rounded-[2px] font-mono font-bold text-xs uppercase tracking-wider transition-colors",
            "badge": "inline-flex items-center px-2 py-0.5 rounded-[2px] font-mono text-[11px] font-bold bg-[#1a1f26] text-[#f59e0b] border border-[#f59e0b]/30",
            "input": "bg-[#050608] border border-[#21262d] rounded-[2px] px-3 py-1.5 font-mono text-xs text-[#f0f6fc] focus:outline-none focus:border-[#f59e0b]",
        },
    },
    DesignArchetype.NORDIC_MINIMAL.value: {
        "name": "Nordic Minimal",
        "description": "Pure Scandinavian restraint inspired by Teenage Engineering and modern Copenhagen design. Soothing neutral grays, spacious negative space, pebble-smooth radii, and focused single-accent pops.",
        "mode": "light",
        "fonts": {
            "sans": "'Inter', 'Geist', -apple-system, sans-serif",
            "serif": "'Newsreader', serif",
            "mono": "'JetBrains Mono', monospace",
        },
        "type_scale": TypeScaleRatio.MAJOR_SECOND.value,
        "colors": {
            "background": "#f4f4f5",
            "surface": "#ffffff",
            "surface_hover": "#fafafa",
            "border": "#e4e4e7",
            "border_subtle": "#f4f4f5",
            "primary": "#18181b",
            "primary_hover": "#27272a",
            "primary_foreground": "#ffffff",
            "secondary": "#e4e4e7",
            "secondary_foreground": "#18181b",
            "accent": "#ef4444",
            "muted": "#f4f4f5",
            "text_primary": "#18181b",
            "text_secondary": "#71717a",
            "text_muted": "#a1a1aa",
            "glow": "rgba(239, 68, 68, 0.15)",
            "status_success": "#16a34a",
            "status_warning": "#d97706",
            "status_error": "#dc2626",
        },
        "radius": RadiusScale(none="0px", sm="6px", md="10px", lg="16px", xl="22px", full="9999px"),
        "shadows": ShadowTokens(
            sm="0 1px 3px rgba(0, 0, 0, 0.05)",
            md="0 4px 12px rgba(0, 0, 0, 0.05)",
            lg="0 10px 24px -2px rgba(0, 0, 0, 0.06)",
            glow="0 0 16px rgba(239, 68, 68, 0.2)",
        ),
        "custom_classes": {
            "card": "bg-white border border-[#e4e4e7] rounded-xl p-6 shadow-sm",
            "button_primary": "bg-[#18181b] hover:bg-[#27272a] text-white px-5 py-2 rounded-lg text-sm font-medium transition-colors",
            "badge": "inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-[#e4e4e7] text-[#18181b]",
            "input": "bg-white border border-[#e4e4e7] rounded-lg px-3.5 py-2 text-sm text-[#18181b] focus:outline-none focus:border-[#18181b]",
        },
    },
}


def build_design_system(
    archetype: str = DesignArchetype.OBSIDIAN_LINEAR.value,
    primary_seed_color: Optional[str] = None,
    base_font_size: int = 16,
    type_scale_ratio: str = TypeScaleRatio.MAJOR_THIRD.value,
    mode: Optional[str] = None,
) -> DesignSystemTokens:
    """Compose a full design system token set for the chosen archetype."""
    archetype_key = archetype.lower().strip()
    base_def = ARCHETYPE_DEFINITIONS.get(archetype_key, ARCHETYPE_DEFINITIONS[DesignArchetype.OBSIDIAN_LINEAR.value])

    mode_val = mode if mode else base_def["mode"]

    # Start with base colors
    colors_dict = dict(base_def["colors"])

    # If user provided a seed color, synthesize custom harmonic palette
    if primary_seed_color:
        harmonies = generate_color_harmonies(primary_seed_color)
        colors_dict["primary"] = harmonies["seed"]
        colors_dict["primary_hover"] = harmonies["shade_dark"] if mode_val == "light" else harmonies["tint_light"]
        colors_dict["accent"] = harmonies["complementary"]
        colors_dict["glow"] = f"rgba({hex_to_rgb(primary_seed_color)[0]}, {hex_to_rgb(primary_seed_color)[1]}, {hex_to_rgb(primary_seed_color)[2]}, 0.3)"

    color_tokens = ColorTokens(**colors_dict)

    typography = compute_typography_scale(
        ratio_name=type_scale_ratio or base_def.get("type_scale", TypeScaleRatio.MAJOR_THIRD.value),
        base_font_size=base_font_size,
        sans_font=base_def["fonts"]["sans"],
        serif_font=base_def["fonts"]["serif"],
        mono_font=base_def["fonts"]["mono"],
    )

    spacing = compute_spacing_scale(base_unit=4)

    return DesignSystemTokens(
        archetype=archetype_key,
        mode=mode_val,
        name=base_def["name"],
        description=base_def["description"],
        colors=color_tokens,
        typography=typography,
        spacing=spacing,
        radius=base_def["radius"],
        shadows=base_def["shadows"],
        custom_classes=base_def.get("custom_classes", {}),
    )
