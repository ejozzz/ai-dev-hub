"""Compositional Layout Breakers: Architectural skeletons designed to eliminate predictable AI card grids."""

from typing import Dict, Any, List

LAYOUT_PATTERNS: Dict[str, Dict[str, Any]] = {
    "asymmetric_bento": {
        "name": "Asymmetric Bento Matrix",
        "category": "Dashboard / Feature Grid",
        "description": "Dynamic 12-column bento grid featuring a hero visual span (8 cols), vertical telemetry stack (4 cols), dual square micro-gauges, and a wide panoramic timeline.",
        "best_for": ["Analytics dashboards", "Product showcase", "SaaS home screens"],
        "markup": """
<div class="grid grid-cols-1 md:grid-cols-12 gap-4 w-full">
  <!-- Hero Primary Panel (Span 8) -->
  <div class="md:col-span-8 bg-surface border border-border rounded-xl p-6 shadow-md relative overflow-hidden flex flex-col justify-between min-h-[320px]">
    <div class="flex items-center justify-between">
      <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-primary/10 text-primary border border-primary/20">
        Primary Focus
      </span>
      <span class="text-xs text-text-muted font-mono">LIVE TELEMETRY</span>
    </div>
    <div class="my-6">
      <h2 class="text-3xl font-bold tracking-tight text-text-primary">System Throughput Peak</h2>
      <p class="text-sm text-text-secondary mt-1">Real-time vector pipeline latency stabilized at 1.4ms.</p>
    </div>
    <!-- Visual Graphic / Chart Slot -->
    <div class="w-full h-24 bg-border/20 rounded-lg border border-border/40 flex items-center justify-center text-xs text-text-muted">
      [Interactive Timeline / Area Chart Slot]
    </div>
  </div>

  <!-- Telemetry Stack (Span 4) -->
  <div class="md:col-span-4 bg-surface border border-border rounded-xl p-5 shadow-md flex flex-col justify-between">
    <div>
      <span class="text-xs font-mono uppercase tracking-wider text-text-muted">Node Health</span>
      <div class="mt-4 space-y-3">
        <div class="flex justify-between items-center text-sm">
          <span class="text-text-secondary">Cluster CPU</span>
          <span class="font-mono font-semibold text-text-primary">24.8%</span>
        </div>
        <div class="w-full bg-border/40 h-1.5 rounded-full overflow-hidden">
          <div class="bg-primary h-full rounded-full" style="width: 25%"></div>
        </div>
        <div class="flex justify-between items-center text-sm pt-2">
          <span class="text-text-secondary">Memory Heap</span>
          <span class="font-mono font-semibold text-text-primary">1.2 / 8.0 GB</span>
        </div>
        <div class="w-full bg-border/40 h-1.5 rounded-full overflow-hidden">
          <div class="bg-accent h-full rounded-full" style="width: 15%"></div>
        </div>
      </div>
    </div>
    <button class="w-full mt-6 py-2 px-3 bg-secondary text-secondary-fg text-xs font-medium rounded-lg border border-border hover:bg-surface-hover transition-colors">
      Inspect Cluster
    </button>
  </div>

  <!-- Micro Gauge 1 (Span 4) -->
  <div class="md:col-span-4 bg-surface border border-border rounded-xl p-5 shadow-sm">
    <div class="text-xs font-mono text-text-muted uppercase">Query Volume</div>
    <div class="text-2xl font-bold text-text-primary mt-2">1,248 / s</div>
    <div class="text-xs text-emerald-400 mt-1 flex items-center gap-1">
      <span>↑ 14.2%</span> <span class="text-text-muted">vs last hour</span>
    </div>
  </div>

  <!-- Micro Gauge 2 (Span 4) -->
  <div class="md:col-span-4 bg-surface border border-border rounded-xl p-5 shadow-sm">
    <div class="text-xs font-mono text-text-muted uppercase">Memory Cache Hit</div>
    <div class="text-2xl font-bold text-text-primary mt-2">99.4%</div>
    <div class="text-xs text-text-muted mt-1">Deterministic cache warm</div>
  </div>

  <!-- Micro Gauge 3 (Span 4) -->
  <div class="md:col-span-4 bg-surface border border-border rounded-xl p-5 shadow-sm">
    <div class="text-xs font-mono text-text-muted uppercase">Active Workers</div>
    <div class="text-2xl font-bold text-text-primary mt-2">18 Online</div>
    <div class="text-xs text-text-muted mt-1">Zero idle contention</div>
  </div>
</div>
""",
    },
    "editorial_split": {
        "name": "Editorial Split-Screen Spread",
        "category": "Hero / Content & Controls",
        "description": "High-end magazine aesthetic with an asymmetric 45/55 split: literary typography anchoring the left pane, and interactive controls/metrics on the right.",
        "best_for": ["Landing headers", "Philosophy / About screens", "Settings with detailed documentation"],
        "markup": """
<div class="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center w-full py-6">
  <!-- Left Editorial Anchor (5 Cols) -->
  <div class="lg:col-span-5 space-y-6">
    <span class="text-xs font-mono tracking-widest uppercase text-accent font-semibold">ISSUE № 04 — AUTONOMY</span>
    <h1 class="text-4xl lg:text-5xl font-serif font-normal text-text-primary leading-[1.1] tracking-tight">
      Orchestrating agents with absolute optical precision.
    </h1>
    <p class="text-base text-text-secondary leading-relaxed font-sans">
      We abandon boilerplate templates in pursuit of tactile clarity. Every border, token, and typographic curve is computed through proportional modular geometry.
    </p>
    <div class="pt-2 flex items-center gap-4">
      <button class="px-5 py-2.5 bg-primary text-primary-fg font-medium text-sm rounded transition-all shadow-md">
        Deploy Strategy
      </button>
      <span class="text-xs text-text-muted font-mono">v2.4.0-STABLE</span>
    </div>
  </div>

  <!-- Right Interactive Stage (7 Cols) -->
  <div class="lg:col-span-7 bg-surface border border-border rounded-2xl p-8 shadow-xl relative">
    <div class="flex items-center justify-between pb-6 border-b border-border-subtle">
      <div>
        <h3 class="text-lg font-semibold text-text-primary">Pipeline Calibration</h3>
        <p class="text-xs text-text-muted">Adjust hyper-parameters for autonomous loop</p>
      </div>
      <span class="inline-flex items-center px-2 py-1 rounded text-xs font-mono bg-border/40 text-text-primary">
        PROFILE: ACTIVE
      </span>
    </div>
    
    <div class="mt-6 space-y-6">
      <div>
        <div class="flex justify-between text-xs font-medium text-text-secondary mb-2">
          <span>Feedback Iteration Ceiling</span>
          <span class="font-mono text-text-primary">5 Passes</span>
        </div>
        <div class="w-full bg-border/50 h-2 rounded-full overflow-hidden">
          <div class="bg-primary h-full rounded-full" style="width: 60%"></div>
        </div>
      </div>

      <div class="p-4 bg-background border border-border-subtle rounded-xl flex items-center justify-between">
        <div>
          <div class="text-sm font-medium text-text-primary">Automated Contrast Enforcement</div>
          <div class="text-xs text-text-muted">Verify WCAG 2.1 compliance before commit</div>
        </div>
        <div class="w-10 h-6 bg-primary rounded-full relative cursor-pointer">
          <div class="w-4 h-4 bg-white rounded-full absolute right-1 top-1"></div>
        </div>
      </div>
    </div>
  </div>
</div>
""",
    },
    "telemetry_hud": {
        "name": "Dense Telemetry HUD & Cockpit",
        "category": "Pro-Ops / Telemetry",
        "description": "High-density cockpit layout with corner bracket clip styling, monospace indicators, status pips, and live sparkline metrics.",
        "best_for": ["Developer tools", "DevOps command centers", "Fintech trading consoles"],
        "markup": """
<div class="w-full bg-surface border border-border rounded p-4 font-mono text-xs space-y-4 shadow-2xl">
  <!-- HUD Header Bar -->
  <div class="flex items-center justify-between pb-3 border-b border-border">
    <div class="flex items-center gap-3">
      <div class="flex items-center gap-1.5">
        <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
        <span class="font-bold text-text-primary uppercase tracking-wider">HUD // TELEMETRY ACTIVE</span>
      </div>
      <span class="text-text-muted">|</span>
      <span class="text-text-secondary">SYSTEM 01_CORE</span>
    </div>
    <div class="flex items-center gap-4 text-text-muted">
      <span>UPTIME: 14D 06H</span>
      <span class="text-primary font-bold">MODE: ARMORED</span>
    </div>
  </div>

  <!-- 3-Column Diagnostic Matrix -->
  <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
    <div class="p-3 bg-background border border-border/80 rounded relative">
      <div class="text-[10px] text-text-muted uppercase tracking-widest">MEM_BANDWIDTH</div>
      <div class="text-xl font-bold text-text-primary mt-1">48.2 GB/s</div>
      <div class="mt-2 text-[10px] text-primary">STATUS: NOMINAL (98.4%)</div>
    </div>
    <div class="p-3 bg-background border border-border/80 rounded relative">
      <div class="text-[10px] text-text-muted uppercase tracking-widest">PACKET_DROP</div>
      <div class="text-xl font-bold text-emerald-400 mt-1">0.0001%</div>
      <div class="mt-2 text-[10px] text-text-muted">TOTAL_IN: 8.4M PKTS</div>
    </div>
    <div class="p-3 bg-background border border-border/80 rounded relative">
      <div class="text-[10px] text-text-muted uppercase tracking-widest">THREAD_CONTENTION</div>
      <div class="text-xl font-bold text-amber-400 mt-1">0.02ms</div>
      <div class="mt-2 text-[10px] text-text-muted">LOCK_WAIT: 12us</div>
    </div>
  </div>

  <!-- Terminal Output Strip -->
  <div class="p-3 bg-black/60 rounded border border-border/50 text-[11px] text-text-secondary space-y-1">
    <div class="flex gap-2">
      <span class="text-text-muted">[02:38:19]</span>
      <span class="text-emerald-400">INIT:</span>
      <span>Harness rendering pipeline synchronized with headless Chromium.</span>
    </div>
    <div class="flex gap-2">
      <span class="text-text-muted">[02:38:20]</span>
      <span class="text-primary">AUDIT:</span>
      <span>Contrast score verified: 100/100 WCAG AAA.</span>
    </div>
  </div>
</div>
""",
    },
    "floating_dock": {
        "name": "Floating Dynamic Island & Action Dock",
        "category": "Navigation / App Toolbar",
        "description": "Minimalist floating frosted glass island dock with grouped tool icons, command shortcut, and active status indicators.",
        "best_for": ["Editor bottom toolbars", "Floating action palettes", "Global command menus"],
        "markup": """
<div class="w-full flex items-center justify-center p-4">
  <div class="inline-flex items-center gap-2 px-4 py-2.5 bg-surface/80 backdrop-blur-xl border border-white/10 rounded-full shadow-2xl">
    <div class="flex items-center gap-1.5 pr-3 border-r border-border">
      <div class="w-2 h-2 rounded-full bg-primary animate-pulse"></div>
      <span class="text-xs font-semibold text-text-primary">Antigravity</span>
    </div>
    
    <div class="flex items-center gap-1 text-text-secondary">
      <button class="p-2 hover:text-text-primary hover:bg-white/5 rounded-full transition-colors text-xs font-medium">Overview</button>
      <button class="p-2 text-primary bg-primary/10 rounded-full transition-colors text-xs font-medium">Design</button>
      <button class="p-2 hover:text-text-primary hover:bg-white/5 rounded-full transition-colors text-xs font-medium">Audits</button>
      <button class="p-2 hover:text-text-primary hover:bg-white/5 rounded-full transition-colors text-xs font-medium">Export</button>
    </div>

    <div class="pl-3 border-l border-border flex items-center gap-2">
      <kbd class="px-2 py-0.5 text-[10px] font-mono bg-border/40 text-text-muted rounded border border-border">⌘K</kbd>
    </div>
  </div>
</div>
""",
    },
}


def get_layout_pattern(pattern_name: str) -> Dict[str, Any]:
    """Retrieve markup and metadata for a specific compositional layout pattern."""
    key = pattern_name.lower().strip()
    if key in LAYOUT_PATTERNS:
        return LAYOUT_PATTERNS[key]
    return LAYOUT_PATTERNS["asymmetric_bento"]


def list_layout_patterns() -> List[Dict[str, Any]]:
    """List all available compositional layout patterns."""
    return [
        {
            "id": k,
            "name": v["name"],
            "category": v["category"],
            "description": v["description"],
            "best_for": v["best_for"],
        }
        for k, v in LAYOUT_PATTERNS.items()
    ]
