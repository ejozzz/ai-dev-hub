"""Token Bridge: Transpiles DesignSystemTokens to Tailwind, CSS Custom Properties, Flutter ThemeData, and W3C JSON."""

import json
from typing import Dict, Any
from uiux_design_harness.models import DesignSystemTokens, ExportFormat


def tokens_to_tailwind(tokens: DesignSystemTokens) -> str:
    """Generate Tailwind CSS configuration (JavaScript module export)."""
    c = tokens.colors
    r = tokens.radius
    s = tokens.shadows
    t = tokens.typography

    config = {
        "darkMode": "class",
        "theme": {
            "extend": {
                "colors": {
                    "bg": c.background,
                    "surface": {
                        "DEFAULT": c.surface,
                        "hover": c.surface_hover,
                    },
                    "border": {
                        "DEFAULT": c.border,
                        "subtle": c.border_subtle,
                    },
                    "primary": {
                        "DEFAULT": c.primary,
                        "hover": c.primary_hover,
                        "foreground": c.primary_foreground,
                    },
                    "secondary": {
                        "DEFAULT": c.secondary,
                        "foreground": c.secondary_foreground,
                    },
                    "accent": c.accent,
                    "muted": c.muted,
                    "text": {
                        "primary": c.text_primary,
                        "secondary": c.text_secondary,
                        "muted": c.text_muted,
                    },
                    "status": {
                        "success": c.status_success,
                        "warning": c.status_warning,
                        "error": c.status_error,
                    },
                },
                "fontFamily": {
                    "sans": [t.font_family_sans],
                    "serif": [t.font_family_serif],
                    "mono": [t.font_family_mono],
                },
                "fontSize": {
                    "h1": [t.h1.font_size, {"lineHeight": t.h1.line_height, "letterSpacing": t.h1.letter_spacing, "fontWeight": t.h1.font_weight}],
                    "h2": [t.h2.font_size, {"lineHeight": t.h2.line_height, "letterSpacing": t.h2.letter_spacing, "fontWeight": t.h2.font_weight}],
                    "h3": [t.h3.font_size, {"lineHeight": t.h3.line_height, "letterSpacing": t.h3.letter_spacing, "fontWeight": t.h3.font_weight}],
                    "h4": [t.h4.font_size, {"lineHeight": t.h4.line_height, "letterSpacing": t.h4.letter_spacing, "fontWeight": t.h4.font_weight}],
                    "body-lg": [t.body_large.font_size, {"lineHeight": t.body_large.line_height, "letterSpacing": t.body_large.letter_spacing}],
                    "body": [t.body.font_size, {"lineHeight": t.body.line_height, "letterSpacing": t.body.letter_spacing}],
                    "caption": [t.caption.font_size, {"lineHeight": t.caption.line_height, "letterSpacing": t.caption.letter_spacing}],
                    "code": [t.code.font_size, {"lineHeight": t.code.line_height}],
                },
                "borderRadius": {
                    "none": r.none,
                    "sm": r.sm,
                    "md": r.md,
                    "lg": r.lg,
                    "xl": r.xl,
                    "full": r.full,
                },
                "boxShadow": {
                    "sm": s.sm,
                    "md": s.md,
                    "lg": s.lg,
                    "glow": s.glow,
                },
            }
        }
    }
    return f"/** @type {{import('tailwindcss').Config}} */\nmodule.exports = {json.dumps(config, indent=2)};"


def tokens_to_css(tokens: DesignSystemTokens) -> str:
    """Generate CSS Custom Properties stylesheet."""
    c = tokens.colors
    r = tokens.radius
    s = tokens.shadows
    t = tokens.typography

    css_lines = [
        f"/* Archetype: {tokens.name} ({tokens.archetype}) - {tokens.mode} mode */",
        f":root, [data-theme='{tokens.archetype}'] {{",
        "  /* Colors */",
        f"  --color-bg: {c.background};",
        f"  --color-surface: {c.surface};",
        f"  --color-surface-hover: {c.surface_hover};",
        f"  --color-border: {c.border};",
        f"  --color-border-subtle: {c.border_subtle};",
        f"  --color-primary: {c.primary};",
        f"  --color-primary-hover: {c.primary_hover};",
        f"  --color-primary-foreground: {c.primary_foreground};",
        f"  --color-secondary: {c.secondary};",
        f"  --color-secondary-foreground: {c.secondary_foreground};",
        f"  --color-accent: {c.accent};",
        f"  --color-muted: {c.muted};",
        f"  --color-text-primary: {c.text_primary};",
        f"  --color-text-secondary: {c.text_secondary};",
        f"  --color-text-muted: {c.text_muted};",
        f"  --color-glow: {c.glow};",
        f"  --color-status-success: {c.status_success};",
        f"  --color-status-warning: {c.status_warning};",
        f"  --color-status-error: {c.status_error};",
        "",
        "  /* Typography */",
        f"  --font-sans: {t.font_family_sans};",
        f"  --font-serif: {t.font_family_serif};",
        f"  --font-mono: {t.font_family_mono};",
        f"  --text-h1: {t.h1.font_size};",
        f"  --text-h2: {t.h2.font_size};",
        f"  --text-h3: {t.h3.font_size};",
        f"  --text-h4: {t.h4.font_size};",
        f"  --text-body: {t.body.font_size};",
        f"  --text-caption: {t.caption.font_size};",
        f"  --text-code: {t.code.font_size};",
        "",
        "  /* Radii */",
        f"  --radius-sm: {r.sm};",
        f"  --radius-md: {r.md};",
        f"  --radius-lg: {r.lg};",
        f"  --radius-xl: {r.xl};",
        "",
        "  /* Shadows & Glows */",
        f"  --shadow-sm: {s.sm};",
        f"  --shadow-md: {s.md};",
        f"  --shadow-lg: {s.lg};",
        f"  --shadow-glow: {s.glow};",
        "}",
    ]
    return "\n".join(css_lines)


def tokens_to_flutter(tokens: DesignSystemTokens) -> str:
    """Generate Flutter Dart ThemeData configuration snippet."""
    c = tokens.colors
    is_dark = tokens.mode == "dark"
    brightness = "Brightness.dark" if is_dark else "Brightness.light"

    def clean_hex(color_str: str) -> str:
        clean = color_str.strip().lstrip("#")
        if len(clean) == 6:
            return f"0xFF{clean.upper()}"
        elif len(clean) == 8:
            return f"0x{clean.upper()}"
        return "0xFF808080"

    flutter_code = f"""// Generated Flutter Theme for {tokens.name} ({tokens.archetype})
import 'package:flutter/material.dart';

class AppTheme {{
  static ThemeData get theme {{
    return ThemeData(
      brightness: {brightness},
      scaffoldBackgroundColor: const Color({clean_hex(c.background)}),
      cardColor: const Color({clean_hex(c.surface)}),
      dividerColor: const Color({clean_hex(c.border)}),
      colorScheme: const ColorScheme(
        brightness: {brightness},
        primary: Color({clean_hex(c.primary)}),
        onPrimary: Color({clean_hex(c.primary_foreground)}),
        secondary: Color({clean_hex(c.secondary)}),
        onSecondary: Color({clean_hex(c.secondary_foreground)}),
        error: Color({clean_hex(c.status_error)}),
        onError: Colors.white,
        surface: Color({clean_hex(c.surface)}),
        onSurface: Color({clean_hex(c.text_primary)}),
      ),
      fontFamily: {tokens.typography.font_family_sans.split(',')[0].strip()},
      textTheme: const TextTheme(
        displayLarge: TextStyle(fontSize: {tokens.typography.h1.font_size.replace('px', '')}, fontWeight: FontWeight.bold, color: Color({clean_hex(c.text_primary)})),
        headlineMedium: TextStyle(fontSize: {tokens.typography.h2.font_size.replace('px', '')}, fontWeight: FontWeight.w600, color: Color({clean_hex(c.text_primary)})),
        titleLarge: TextStyle(fontSize: {tokens.typography.h3.font_size.replace('px', '')}, fontWeight: FontWeight.w600, color: Color({clean_hex(c.text_primary)})),
        bodyLarge: TextStyle(fontSize: {tokens.typography.body.font_size.replace('px', '')}, color: Color({clean_hex(c.text_primary)})),
        bodyMedium: TextStyle(fontSize: {tokens.typography.caption.font_size.replace('px', '')}, color: Color({clean_hex(c.text_secondary)})),
      ),
    );
  }}
}}
"""
    return flutter_code


def tokens_to_w3c_json(tokens: DesignSystemTokens) -> str:
    """Generate standard W3C DTCG (Design Tokens Community Group) JSON representation."""
    c = tokens.colors
    r = tokens.radius
    s = tokens.shadows

    dtcg = {
        "$schema": "https://design-tokens.github.io/community-group/format/",
        "name": tokens.name,
        "archetype": tokens.archetype,
        "color": {
            "background": {"$value": c.background, "$type": "color"},
            "surface": {"$value": c.surface, "$type": "color"},
            "border": {"$value": c.border, "$type": "color"},
            "primary": {"$value": c.primary, "$type": "color"},
            "accent": {"$value": c.accent, "$type": "color"},
            "text": {
                "primary": {"$value": c.text_primary, "$type": "color"},
                "secondary": {"$value": c.text_secondary, "$type": "color"},
            },
            "status": {
                "success": {"$value": c.status_success, "$type": "color"},
                "warning": {"$value": c.status_warning, "$type": "color"},
                "error": {"$value": c.status_error, "$type": "color"},
            },
        },
        "borderRadius": {
            "sm": {"$value": r.sm, "$type": "dimension"},
            "md": {"$value": r.md, "$type": "dimension"},
            "lg": {"$value": r.lg, "$type": "dimension"},
        },
        "shadow": {
            "sm": {"$value": s.sm, "$type": "shadow"},
            "md": {"$value": s.md, "$type": "shadow"},
            "glow": {"$value": s.glow, "$type": "shadow"},
        },
    }
    return json.dumps(dtcg, indent=2)


def transpile_tokens(tokens: DesignSystemTokens, target_format: str) -> Dict[str, str]:
    """Transpile tokens into requested format or all formats."""
    fmt = target_format.lower().strip()
    if fmt == ExportFormat.TAILWIND.value:
        content = tokens_to_tailwind(tokens)
        return {"format": "tailwind", "content": content, "filename": "tailwind.config.js"}
    elif fmt == ExportFormat.CSS.value:
        content = tokens_to_css(tokens)
        return {"format": "css", "content": content, "filename": "tokens.css"}
    elif fmt == ExportFormat.FLUTTER.value:
        content = tokens_to_flutter(tokens)
        return {"format": "flutter", "content": content, "filename": "theme.dart"}
    elif fmt == ExportFormat.W3C_JSON.value or fmt == "json":
        content = tokens_to_w3c_json(tokens)
        return {"format": "w3c_json", "content": content, "filename": "design-tokens.json"}
    elif fmt == "all":
        return {
            "tailwind": tokens_to_tailwind(tokens),
            "css": tokens_to_css(tokens),
            "flutter": tokens_to_flutter(tokens),
            "w3c_json": tokens_to_w3c_json(tokens),
        }
    else:
        # Default to CSS
        return {"format": "css", "content": tokens_to_css(tokens), "filename": "tokens.css"}
