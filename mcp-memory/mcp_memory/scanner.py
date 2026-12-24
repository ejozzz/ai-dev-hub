"""Workspace scanner to automatically discover and index past projects."""

import json
from pathlib import Path
from typing import Dict, List, Optional
from mcp_memory.models import ProjectItem


def detect_tech_stack(project_dir: Path) -> List[str]:
    stack = set()
    
    # Python detection
    if (project_dir / "pyproject.toml").exists() or (project_dir / "requirements.txt").exists() or (project_dir / "setup.py").exists():
        stack.add("Python")
        if (project_dir / "pyproject.toml").exists():
            content = (project_dir / "pyproject.toml").read_text(encoding="utf-8", errors="ignore")
            if "fastmcp" in content.lower():
                stack.add("FastMCP")
            if "sqlite" in content.lower() or "sqlite-vec" in content.lower():
                stack.add("SQLite")
            if "paramiko" in content.lower():
                stack.add("SSH/Paramiko")
            if "oracledb" in content.lower():
                stack.add("OracleDB")

    # TypeScript / Node / Vite / Tauri detection
    if (project_dir / "package.json").exists():
        stack.add("TypeScript/Node")
        try:
            pkg = json.loads((project_dir / "package.json").read_text(encoding="utf-8", errors="ignore"))
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
            if "vite" in deps:
                stack.add("Vite")
            if "react" in deps:
                stack.add("React")
            if "@tauri-apps/api" in deps or (project_dir / "src-tauri").exists():
                stack.add("Tauri")
        except Exception:
            pass

    # Go / Rust / Docker
    if (project_dir / "go.mod").exists():
        stack.add("Go")
    if (project_dir / "Cargo.toml").exists():
        stack.add("Rust")
    if (project_dir / "Dockerfile").exists() or (project_dir / "docker-compose.yml").exists():
        stack.add("Docker")

    return sorted(list(stack)) if stack else ["General"]


def extract_readme_summary(project_dir: Path) -> tuple[str, List[str]]:
    readme_path = None
    for name in ["README.md", "readme.md", "README"]:
        cand = project_dir / name
        if cand.exists():
            readme_path = cand
            break

    if not readme_path:
        return f"Project directory at {project_dir.name}", []

    lines = readme_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    summary_lines = []
    features = []

    capturing_features = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # Skip header
        if stripped.startswith("# ") and not summary_lines:
            continue
        if any(h in stripped.lower() for h in ["## feature", "## capabilities", "## key feature", "## core functionality"]):
            capturing_features = True
            continue
        if capturing_features:
            if stripped.startswith("## "):
                capturing_features = False
            elif stripped.startswith("- ") or stripped.startswith("* "):
                features.append(stripped.lstrip("-* ").strip())
        elif not summary_lines and not stripped.startswith("#"):
            summary_lines.append(stripped)

    summary = " ".join(summary_lines[:2]) if summary_lines else f"{project_dir.name} codebase"
    return summary, features[:6]
