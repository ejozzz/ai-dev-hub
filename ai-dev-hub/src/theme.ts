import { useEffect, useState } from "react";

export type Theme = "light" | "dark";

const KEY = "ai-dev-hub-theme";

function initial(): Theme {
  const saved = localStorage.getItem(KEY) as Theme | null;
  if (saved === "light" || saved === "dark") return saved;
  // Graphite Workbench defaults to dark for a quiet desktop-tool aesthetic.
  return "dark";
}

/** Applies the theme to <html data-theme>, syncs colorScheme, and persists the choice. */
export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(initial);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.style.colorScheme = theme;
    localStorage.setItem(KEY, theme);
  }, [theme]);

  return [theme, setTheme];
}
