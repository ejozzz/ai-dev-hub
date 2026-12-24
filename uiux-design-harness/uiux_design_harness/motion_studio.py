"""Micro-Motion & Spring Physics Studio: Physics-calibrated cubic-bezier spring curves, stagger matrices, and keyframe animations."""

from typing import Dict, Any, List

SPRING_CURVES = {
    "snappy": {
        "bezier": "cubic-bezier(0.16, 1, 0.3, 1)",
        "duration": "280ms",
        "description": "High-velocity deceleration spring (Raycast/Apple standard). Optimal for modals, drawers, and menus.",
        "tailwind_class": "ease-[cubic-bezier(0.16,1,0.3,1)] duration-[280ms]",
    },
    "bouncy": {
        "bezier": "cubic-bezier(0.34, 1.56, 0.64, 1)",
        "duration": "350ms",
        "description": "Playful overshoot spring. Ideal for toggle switches, badge pops, and celebratory micro-interactions.",
        "tailwind_class": "ease-[cubic-bezier(0.34,1.56,0.64,1)] duration-[350ms]",
    },
    "fluid": {
        "bezier": "cubic-bezier(0.25, 0.1, 0.25, 1)",
        "duration": "400ms",
        "description": "Natural kinetic easing. Best for page transitions, tab switches, and large container morphing.",
        "tailwind_class": "ease-[cubic-bezier(0.25,0.1,0.25,1)] duration-[400ms]",
    },
    "stiff": {
        "bezier": "cubic-bezier(0.05, 0.9, 0.1, 1)",
        "duration": "180ms",
        "description": "Ultra-responsive micro-easing. Best for tooltips, hover glows, and instant tactile feedback.",
        "tailwind_class": "ease-[cubic-bezier(0.05,0.9,0.1,1)] duration-[180ms]",
    },
}


def generate_motion_css() -> str:
    """Generate complete CSS stylesheet defining keyframes, spring curves, and stagger utilities."""
    return """/* Calibrated Spring Physics & Micro-Interactions */
:root {
  --spring-snappy: cubic-bezier(0.16, 1, 0.3, 1);
  --spring-bouncy: cubic-bezier(0.34, 1.56, 0.64, 1);
  --spring-fluid: cubic-bezier(0.25, 0.1, 0.25, 1);
  --spring-stiff: cubic-bezier(0.05, 0.9, 0.1, 1);
}

/* Keyframe Animations */
@keyframes shimmer {
  0% { background-position: -200% 0; }
  100% { background-position: 200% 0; }
}

@keyframes pulseGlow {
  0%, 100% { opacity: 0.35; transform: scale(1); }
  50% { opacity: 0.75; transform: scale(1.03); }
}

@keyframes entryFloat {
  0% { opacity: 0; transform: translateY(10px) scale(0.98); }
  100% { opacity: 1; transform: translateY(0) scale(1); }
}

/* Motion Utility Classes */
.motion-snappy {
  transition: all 280ms var(--spring-snappy);
}

.motion-bouncy {
  transition: all 350ms var(--spring-bouncy);
}

.motion-fluid {
  transition: all 400ms var(--spring-fluid);
}

.motion-stiff {
  transition: all 180ms var(--spring-stiff);
}

.animate-shimmer {
  background: linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.08) 50%, rgba(255,255,255,0) 100%);
  background-size: 200% 100%;
  animation: shimmer 2s infinite linear;
}

.animate-pulse-glow {
  animation: pulseGlow 3s infinite ease-in-out;
}

.animate-entry {
  animation: entryFloat 320ms var(--spring-snappy) forwards;
}

/* Stagger Matrix for Lists & Grids */
.stagger-1 { animation-delay: 40ms; }
.stagger-2 { animation-delay: 80ms; }
.stagger-3 { animation-delay: 120ms; }
.stagger-4 { animation-delay: 160ms; }
.stagger-5 { animation-delay: 200ms; }
.stagger-6 { animation-delay: 240ms; }
"""


def generate_motion_system(target_framework: str = "tailwind") -> Dict[str, Any]:
    """Generate complete spring motion physics system for Tailwind, CSS, or Framer Motion."""
    fmt = target_framework.lower().strip()

    css_sheet = generate_motion_css()

    tailwind_extend = {
        "transitionTimingFunction": {
            "snappy": "cubic-bezier(0.16, 1, 0.3, 1)",
            "bouncy": "cubic-bezier(0.34, 1.56, 0.64, 1)",
            "fluid": "cubic-bezier(0.25, 0.1, 0.25, 1)",
            "stiff": "cubic-bezier(0.05, 0.9, 0.1, 1)",
        },
        "keyframes": {
            "shimmer": {"0%": {"backgroundPosition": "-200% 0"}, "100%": {"backgroundPosition": "200% 0"}},
            "pulseGlow": {"0%, 100%": {"opacity": "0.35", "transform": "scale(1)"}, "50%": {"opacity": "0.75", "transform": "scale(1.03)"}},
            "entryFloat": {"0%": {"opacity": "0", "transform": "translateY(10px) scale(0.98)"}, "100%": {"opacity": "1", "transform": "translateY(0) scale(1)"}},
        },
        "animation": {
            "shimmer": "shimmer 2s infinite linear",
            "pulse-glow": "pulseGlow 3s infinite ease-in-out",
            "entry": "entryFloat 320ms cubic-bezier(0.16, 1, 0.3, 1) forwards",
        },
    }

    framer_motion_variants = """// Framer Motion Spring Variants
export const springTransition = {
  snappy: { type: 'spring', damping: 25, stiffness: 350 },
  bouncy: { type: 'spring', damping: 15, stiffness: 300 },
  fluid: { type: 'spring', damping: 30, stiffness: 200 },
  stiff: { type: 'spring', damping: 30, stiffness: 500 },
};

export const staggerContainer = {
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: {
      staggerChildren: 0.05,
    },
  },
};

export const floatItem = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0, transition: springTransition.snappy },
};
"""

    return {
        "curves": SPRING_CURVES,
        "css_stylesheet": css_sheet,
        "tailwind_config_snippet": tailwind_extend,
        "framer_motion_code": framer_motion_variants,
    }
