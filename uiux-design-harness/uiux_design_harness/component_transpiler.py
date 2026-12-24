"""Universal Component Transpiler: Compiles HTML/Tailwind markup to React 19 (TSX), Vue 3 SFC, Svelte 5, and Flutter Dart."""

import re
from typing import Dict, Any, List, Set, Tuple


def html_to_jsx(html: str) -> Tuple[str, List[str]]:
    """Convert HTML string to clean JSX syntax."""
    jsx = html

    # Replace class with className
    jsx = re.sub(r'\bclass="', 'className="', jsx)

    # Replace for with htmlFor
    jsx = re.sub(r'\bfor="', 'htmlFor="', jsx)

    # Replace tabindex with tabIndex
    jsx = re.sub(r'\btabindex="', 'tabIndex="', jsx)

    # Self-close void tags
    void_tags = ["input", "img", "br", "hr", "area", "base", "col", "embed", "link", "meta", "param", "source", "track", "wbr"]
    for tag in void_tags:
        jsx = re.sub(rf'<({tag}\b[^>]*?)(?<!/)>', r'<\1 />', jsx, flags=re.IGNORECASE)

    # Convert inline styles: style="color: red; margin-top: 10px;" -> style={{ color: 'red', marginTop: '10px' }}
    def style_replacer(match):
        raw_style = match.group(1)
        pairs = [p.strip() for p in raw_style.split(";") if p.strip()]
        js_pairs = []
        for pair in pairs:
            if ":" in pair:
                k, v = pair.split(":", 1)
                k = k.strip()
                v = v.strip().strip("'").strip('"')
                # camelCase property
                camel_k = re.sub(r'-([a-z])', lambda m: m.group(1).upper(), k)
                js_pairs.append(f"{camel_k}: '{v}'")
        return f"style={{{{ {', '.join(js_pairs)} }}}}"

    jsx = re.sub(r'style="([^"]*?)"', style_replacer, jsx)

    # Convert Lucide icons: <i data-lucide="check"></i> -> <Check className="..." />
    discovered_icons: Set[str] = set()

    def lucide_replacer(match):
        attrs = match.group(1)
        icon_name_match = re.search(r'data-lucide="([^"]+)"', attrs)
        if icon_name_match:
            raw_name = icon_name_match.group(1)
            # PascalCase icon name: arrow-right -> ArrowRight
            pascal_name = "".join(word.capitalize() for word in raw_name.split("-"))
            discovered_icons.add(pascal_name)
            cleaned_attrs = re.sub(r'data-lucide="[^"]+"', '', attrs).strip()
            return f"<{pascal_name} {cleaned_attrs} />"
        return match.group(0)

    jsx = re.sub(r'<i\b([^>]*?)>\s*</i>', lucide_replacer, jsx)

    return jsx, list(discovered_icons)


def transpile_to_react(html: str, component_name: str = "BespokeComponent") -> str:
    """Generate production-ready React 19 TypeScript (TSX) component."""
    jsx_body, icons = html_to_jsx(html)

    icon_import = f"import {{ {', '.join(sorted(icons))} }} from 'lucide-react';\n" if icons else ""
    class_prop = '{"bespoke-root " + className}'

    react_code = f"""import React, {{ useState }} from 'react';
{icon_import}
export interface {component_name}Props {{
  className?: string;
  onAction?: () => void;
  title?: string;
}}

export const {component_name}: React.FC<{component_name}Props> = ({{
  className = '',
  onAction,
  title,
}}) => {{
  const [isActive, setIsActive] = useState(false);

  return (
    <div className={class_prop}>
      {jsx_body}
    </div>
  );
}};

export default {component_name};
"""
    return react_code


def transpile_to_vue(html: str, component_name: str = "BespokeComponent") -> str:
    """Generate Vue 3 Single File Component (SFC) with <script setup lang="ts">."""
    vue_code = f"""<script setup lang="ts">
import {{ ref }} from 'vue';

interface Props {{
  title?: string;
  className?: string;
}}

const props = withDefaults(defineProps<Props>(), {{
  title: '',
  className: '',
}});

const emit = defineEmits<{{
  (e: 'action'): void;
}}>();

const isActive = ref(false);
</script>

<template>
  <div :class="['bespoke-root', props.className]">
    {html}
  </div>
</template>

<style scoped>
/* Scoped overrides if needed */
</style>
"""
    return vue_code


def transpile_to_svelte(html: str, component_name: str = "BespokeComponent") -> str:
    """Generate Svelte 5 component with modern runes ($props, $state)."""
    svelte_class_binding = "{className}"
    svelte_code = f"""<script lang="ts">
  interface Props {{
    title?: string;
    class?: string;
    onAction?: () => void;
  }}

  let {{
    title = '',
    class: className = '',
    onAction,
  }}: Props = $props();

  let isActive = $state(false);
</script>

<div class="bespoke-root {svelte_class_binding}">
  {html}
</div>

<style>
  /* Svelte-scoped styling */
</style>
"""
    return svelte_code


def transpile_to_flutter(html: str, component_name: str = "BespokeWidget") -> str:
    """Generate idiomatic Flutter Dart StatelessWidget."""
    # Extract text content for demo
    text_matches = re.findall(r'>([^<]+)<', html)
    clean_texts = [t.strip() for t in text_matches if t.strip()]
    primary_title = clean_texts[0] if clean_texts else "Bespoke Component"
    subtitle = clean_texts[1] if len(clean_texts) > 1 else "Transpiled from UI/UX Design Harness"

    flutter_code = f"""import 'package:flutter/material.dart';

class {component_name} extends StatelessWidget {{
  final VoidCallback? onAction;
  final String title;
  final String subtitle;

  const {component_name}({{
    Key? key,
    this.onAction,
    this.title = '{primary_title}',
    this.subtitle = '{subtitle}',
  }}) : super(key: key);

  @override
  Widget build(BuildContext context) {{
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    return Card(
      elevation: 4,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: theme.dividerColor.withOpacity(0.15),
          width: 1,
        ),
      ),
      color: theme.cardColor,
      child: Padding(
        padding: const EdgeInsets.all(24.0),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: theme.textTheme.headlineSmall?.copyWith(
                fontWeight: FontWeight.bold,
                letterSpacing: -0.5,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              subtitle,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.textTheme.bodyMedium?.color?.withOpacity(0.7),
                height: 1.5,
              ),
            ),
            const SizedBox(height: 20),
            ElevatedButton(
              onPressed: onAction,
              style: ElevatedButton.styleFrom(
                minimumSize: const Size(double.infinity, 44),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(8),
                ),
                backgroundColor: colorScheme.primary,
                foregroundColor: colorScheme.onPrimary,
              ),
              child: const Text('Execute Action'),
            ),
          ],
        ),
      ),
    );
  }}
}}
"""
    return flutter_code


def transpile_component(
    html_content: str,
    target_framework: str = "react",
    component_name: str = "BespokeComponent",
) -> Dict[str, Any]:
    """Transpile HTML/Tailwind markup into requested framework component (react, vue, svelte, flutter, or all)."""
    fmt = target_framework.lower().strip()

    if fmt in ["react", "tsx", "jsx"]:
        code = transpile_to_react(html_content, component_name)
        ext = "tsx"
    elif fmt in ["vue", "vue3"]:
        code = transpile_to_vue(html_content, component_name)
        ext = "vue"
    elif fmt in ["svelte", "svelte5"]:
        code = transpile_to_svelte(html_content, component_name)
        ext = "svelte"
    elif fmt in ["flutter", "dart"]:
        code = transpile_to_flutter(html_content, component_name)
        ext = "dart"
    elif fmt == "all":
        return {
            "success": True,
            "frameworks": {
                "react": {"filename": f"{component_name}.tsx", "code": transpile_to_react(html_content, component_name)},
                "vue": {"filename": f"{component_name}.vue", "code": transpile_to_vue(html_content, component_name)},
                "svelte": {"filename": f"{component_name}.svelte", "code": transpile_to_svelte(html_content, component_name)},
                "flutter": {"filename": f"{component_name}.dart", "code": transpile_to_flutter(html_content, component_name)},
            }
        }
    else:
        code = transpile_to_react(html_content, component_name)
        ext = "tsx"

    return {
        "success": True,
        "framework": fmt,
        "filename": f"{component_name}.{ext}",
        "code": code,
    }
