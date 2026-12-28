"""Clone (shallow) and audit Explainer external GitHub repositories inside vendor/explainer/."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "config/explainer_vendor_repos.json"
VENDOR_DIR = ROOT / "vendor/explainer"
REPORT_PATH = ROOT / "output/explainer/vendor_audit_report.md"


def _detect_stack(repo_dir: Path) -> Dict[str, Any]:
    top_items = sorted([p.name for p in repo_dir.iterdir() if not p.name.startswith(".git")])[:25]
    stack: List[str] = []
    scripts: List[str] = []
    env_keys: List[str] = []

    if (repo_dir / "package.json").exists():
        stack.append("Node/JS")
        try:
            pkg = json.loads((repo_dir / "package.json").read_text(encoding="utf-8", errors="ignore"))
            scripts = list((pkg.get("scripts") or {}).keys())[:8]
        except Exception:
            pass
    if (repo_dir / "pyproject.toml").exists() or (repo_dir / "requirements.txt").exists() or list(repo_dir.glob("*.py")):
        stack.append("Python")
    if (repo_dir / "Dockerfile").exists() or (repo_dir / "docker-compose.yml").exists():
        stack.append("Docker")

    skill_files = [str(p.relative_to(repo_dir)) for p in repo_dir.rglob("SKILL.md")]
    if skill_files:
        stack.append(f"AgentSkill({len(skill_files)})")

    for env_cand in (".env.example", ".env.sample", ".env.template"):
        ep = repo_dir / env_cand
        if ep.exists():
            for ln in ep.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = re.match(r"^\s*([A-Z0-9_]{3,})\s*=", ln)
                if m:
                    env_keys.append(m.group(1))

    readme_p = next((repo_dir / n for n in ("README.md", "readme.md", "Readme.md") if (repo_dir / n).exists()), None)
    readme_lines: List[str] = []
    if readme_p:
        for ln in readme_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if s and not s.startswith("<") and not s.startswith("![") and not s.startswith("[!["):
                readme_lines.append(s)
            if len(readme_lines) >= 14:
                break

    return {
        "stack": stack or ["Docs/Prompts"],
        "top_items": top_items,
        "npm_scripts": scripts,
        "skill_files": skill_files[:6],
        "skill_count": len(skill_files),
        "env_keys": env_keys[:12],
        "summary_line": " | ".join(readme_lines[:3])[:220],
        "readme_preview": "\n".join(readme_lines)[:1200],
    }


def run_audit() -> None:
    VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    repos = data.get("repos") or {}

    git_env = dict(os.environ)
    git_env["GIT_TERMINAL_PROMPT"] = "0"

    md_lines = ["# Explainer Vendor Repositories Audit\n"]
    summary_rows: List[str] = []

    for key, info in repos.items():
        url = (info.get("url") or "").strip()
        role = info.get("role") or ""
        dst = VENDOR_DIR / key

        if not dst.exists():
            print(f"⬇️ Cloning {key} ({role}) ...")
            try:
                res = subprocess.run(
                    ["git", "clone", "--depth", "1", url, str(dst)],
                    env=git_env, text=True, capture_output=True, timeout=150,
                )
            except subprocess.TimeoutExpired:
                print(f"   ⏱️ Timeout cloning {key}")
                summary_rows.append(f"❌ {key:24s} | TIMEOUT")
                continue
            if res.returncode != 0:
                err = (res.stderr or res.stdout or "").strip().splitlines()[-1][:160]
                print(f"   ❌ Failed: {err}")
                summary_rows.append(f"❌ {key:24s} | FAILED: {err}")
                md_lines.append(f"## {key} (FAILED)\n- URL: {url}\n- Error: `{err}`\n")
                continue
        else:
            print(f"✅ Cached: {key}")

        a = _detect_stack(dst)
        st_str = ", ".join(a["stack"])
        env_str = ", ".join(a["env_keys"]) or "none"
        scr_str = ", ".join(a["npm_scripts"][:5]) or "none"
        summary_rows.append(f"✅ {key:24s} | {st_str:28s} | env:[{env_str}] | npm:[{scr_str}]")
        if a["summary_line"]:
            summary_rows.append(f"   ↳ {a['summary_line']}")

        md_lines.append(
            f"## {key} ({role})\n"
            f"- **URL:** {url}\n"
            f"- **Stack:** {st_str}\n"
            f"- **Top Items:** `{', '.join(a['top_items'][:15])}`\n"
            f"- **NPM Scripts:** `{', '.join(a['npm_scripts'])}`\n"
            f"- **Skill Files ({a['skill_count']}):** `{', '.join(a['skill_files'])}`\n"
            f"- **Env Keys:** `{env_str}`\n\n"
            f"```text\n{a['readme_preview']}\n```\n"
        )

    REPORT_PATH.write_text("\n".join(md_lines), encoding="utf-8")
    print("\n" + "=" * 90)
    print("📊 ملخص فحص جميع ريبوز Explainer (11 ريبو):")
    print("=" * 90)
    for row in summary_rows:
        print(row)
    print("=" * 90)
    print(f"📝 التقرير الكامل: {REPORT_PATH}")


if __name__ == "__main__":
    run_audit()
