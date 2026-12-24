"""Pydantic schemas and type definitions for UI/UX Design Harness."""

from enum import Enum
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field


class DesignArchetype(str, Enum):
    OBSIDIAN_LINEAR = "obsidian_linear"
    WARM_EDITORIAL = "warm_editorial"
    NEO_BRUTALIST = "neo_brutalist"
    GLASS_BENTO = "glass_bento"
    CYBER_INDUSTRIAL = "cyber_industrial"
    NORDIC_MINIMAL = "nordic_minimal"


class TypeScaleRatio(str, Enum):
    MINOR_SECOND = "minor_second"       # 1.067
    MAJOR_SECOND = "major_second"       # 1.125
    MINOR_THIRD = "minor_third"         # 1.200
    MAJOR_THIRD = "major_third"         # 1.250
    PERFECT_FOURTH = "perfect_fourth"   # 1.333
    GOLDEN_RATIO = "golden_ratio"       # 1.618


class ExportFormat(str, Enum):
    TAILWIND = "tailwind"
    CSS = "css"
    FLUTTER = "flutter"
    W3C_JSON = "w3c_json"


class ColorTokens(BaseModel):
    background: str
    surface: str
    surface_hover: str
    border: str
    border_subtle: str
    primary: str
    primary_hover: str
    primary_foreground: str
    secondary: str
    secondary_foreground: str
    accent: str
    muted: str
    text_primary: str
    text_secondary: str
    text_muted: str
    glow: str
    status_success: str
    status_warning: str
    status_error: str


class TypographyToken(BaseModel):
    font_size: str
    line_height: str
    letter_spacing: str
    font_weight: str


class TypographyScale(BaseModel):
    font_family_sans: str
    font_family_serif: str
    font_family_mono: str
    h1: TypographyToken
    h2: TypographyToken
    h3: TypographyToken
    h4: TypographyToken
    body_large: TypographyToken
    body: TypographyToken
    caption: TypographyToken
    code: TypographyToken


class SpacingScale(BaseModel):
    unit: str = "px"
    scale: Dict[str, str] = Field(default_factory=dict)


class RadiusScale(BaseModel):
    none: str = "0px"
    sm: str = "4px"
    md: str = "8px"
    lg: str = "12px"
    xl: str = "16px"
    full: str = "9999px"


class ShadowTokens(BaseModel):
    sm: str
    md: str
    lg: str
    glow: str
    border_glow: Optional[str] = None


class DesignSystemTokens(BaseModel):
    archetype: str
    mode: str
    name: str
    description: str
    colors: ColorTokens
    typography: TypographyScale
    spacing: SpacingScale
    radius: RadiusScale
    shadows: ShadowTokens
    custom_classes: Dict[str, str] = Field(default_factory=dict)


class Viewport(BaseModel):
    name: str
    width: int
    height: int


class AuditSeverity(str, Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class AuditIssue(BaseModel):
    category: str  # contrast, touch_target, a11y_label, layout_overflow, focus_outline
    severity: AuditSeverity
    element_selector: str
    description: str
    computed_value: Optional[str] = None
    expected_value: Optional[str] = None
    recommendation: str


class AuditReport(BaseModel):
    score: int  # 0 to 100
    critical_count: int
    warning_count: int
    info_count: int
    issues: List[AuditIssue] = Field(default_factory=list)
    passed_checks: List[str] = Field(default_factory=list)


class StressTestScenario(str, Enum):
    OVERFLOW = "overflow"
    EMPTY = "empty"
    RESPONSIVE = "responsive"
    ALL = "all"


class StressScenarioResult(BaseModel):
    scenario: str
    viewport: str
    passed: bool
    image_path: Optional[str] = None
    image_base64: Optional[str] = None
    diagnostics: List[str] = Field(default_factory=list)


class RenderPreviewResult(BaseModel):
    success: bool
    image_path: Optional[str] = None
    image_base64: Optional[str] = None
    viewport_width: int
    viewport_height: int
    scroll_height: int
    has_horizontal_overflow: bool
    diagnostics: List[str] = Field(default_factory=list)
