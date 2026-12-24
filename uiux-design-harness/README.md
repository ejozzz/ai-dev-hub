# UI/UX Design Harness MCP Server

Autonomous UI/UX Design Harness MCP server providing an **end-to-end autonomous design laboratory**: closed visual feedback loop, parametric vibe synthesis, tactile texture generation, anti-template layout breakers, interaction state matrix, visual craft critique, vision deficiency simulation, dual-theme canvas, chaos stress testing, and universal token transpilation.

---

## 13 Registered MCP Tools

| Tool | Category | Purpose |
|---|---|---|
| **`uiux_synthesize_vibe`** | *Aesthetic Engine* | Synthesizes custom, bespoke design systems from any freeform natural language mood brief (e.g. *"Dieter Rams Braun Audio"*, *"Midnight Bioluminescent Deep Sea"*). |
| **`uiux_blend_archetypes`** | *Aesthetic Engine* | Mathematically blends multiple styles (e.g., `{"warm_editorial": 0.7, "cyber_industrial": 0.3}`). |
| **`uiux_list_archetypes`** | *Aesthetic Engine* | Lists 6 foundation archetypes (`obsidian_linear`, `warm_editorial`, `neo_brutalist`, `glass_bento`, `cyber_industrial`, `nordic_minimal`). |
| **`uiux_generate_design_system`** | *Aesthetic Engine* | Generates mathematical design tokens (modular scales, color harmonies, proportional spacing). |
| **`uiux_capture_interaction_matrix`** | *Sensory & Micro-Craft* | Simulates real browser events and compiles a unified 5-state comparative strip: **Idle**, **Hover**, **Active/Pressed**, **Focused**, and **Disabled**. |
| **`uiux_critique_visual_craft`** | *Design Heuristics* | Evaluates typographic dynamic range (requires $\ge 2.0\times$), color entropy/discipline, 4px/8px modular grid adherence, and breathing room, assigning an **Aesthetic Craft Score (0-100)** and letter grade. |
| **`uiux_simulate_vision`** | *Accessibility* | Renders component through 4 colorblindness conditions (**Protanopia**, **Deuteranopia**, **Tritanopia**, **Achromatopsia**) stitched into a 2x2 grid. |
| **`uiux_render_theme_duo`** | *Multi-Theme* | Renders Dark Mode and Light Mode simultaneously on a split-screen canvas in one high-res snapshot. |
| **`uiux_generate_textures`** | *Sensory & Micro-Craft* | Generates tactile assets: procedural SVG film grain, chromatic mesh gradients, directional 1px rim lights, corner bracket clips. |
| **`uiux_list_layout_patterns`** | *Layout Breakers* | Lists non-standard layout breaker patterns (asymmetric bento, editorial split, telemetry HUD, floating dock). |
| **`uiux_get_layout_pattern`** | *Layout Breakers* | Returns production HTML/Tailwind skeleton for a specific layout pattern. |
| **`uiux_render_preview`** | *Visual Loop* | Headless Chromium 2x Retina render with layout overflow diagnostics and texture overlays (`texture_mode="grain" | "mesh" | "dots" | "grid"`). |
| **`uiux_stress_test`** | *Chaos Testing* | Evaluates durability under extreme international text overflows, zero-records empty state, and responsive viewports. |
| **`uiux_audit_accessibility`** | *Accessibility* | Measures in-page WCAG 2.1 contrast ratios and $\ge 44\times 44\text{px}$ touch targets. |
| **`uiux_export_tokens`** | *Token Bridge* | Transpiles tokens into **Tailwind CSS**, **CSS Custom Properties**, **Flutter Dart (`ThemeData`)**, or **W3C Design Tokens JSON**. |

---

## Test Verification

```bash
# Run the complete test suite (35 automated tests)
python -m pytest tests/ -v
```
Output: **35 passed in 24.92s** (100% pass rate).

---

## Quickstart / Run Server

```bash
python -m uiux_design_harness.server
```
