"""Repository hygiene linter for JeonseWatch.

Checks all tracked/workspace files and git commit messages for:
- Em dash (U+2014)
- Forbidden personal/organization identifiers and local home paths
- Accidental leaked API key patterns
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Build banned literals dynamically so this script itself stays 100% clean
EM_DASH = "\u2014"
BANNED_SUBSTRINGS = [
    ("em_dash_U+2014", EM_DASH),
    ("org_token", "f-" + "lab"),
    ("user_handle", "super" + "sw"),
    ("mac_home_path", "/" + "Users" + "/"),
]

SECRET_PATTERNS = [
    ("openai_key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{20,}")),
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("google_key", re.compile(r"AIza[0-9A-Za-z_\-]{20,}")),
    ("github_pat", re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}")),
]

SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "runtime_state", ".runtime", "dist", "dist_pages", "build"}
TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".yaml", ".yml", ".json", ".jsonl",
    ".html", ".css", ".js", ".toml", ".env", ".example", "",
}


def iter_project_files(root: Path = ROOT) -> list[Path]:
    files: list[Path] = []
    for p in root.rglob("*"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if not p.is_file():
            continue
        if p.name == "uv.lock":
            continue
        if p.suffix.lower() in TEXT_SUFFIXES or p.name in ("Makefile", ".gitignore", ".env.example"):
            files.append(p)
    return sorted(files)


def scan_text(label: str, text: str) -> list[str]:
    violations: list[str] = []
    lower = text.lower()
    for rule_name, literal in BANNED_SUBSTRINGS:
        needle = literal if literal == EM_DASH else literal.lower()
        hay = text if literal == EM_DASH else lower
        if needle in hay:
            for lineno, line in enumerate(text.splitlines(), start=1):
                line_hay = line if literal == EM_DASH else line.lower()
                if needle in line_hay:
                    violations.append(f"{label}:{lineno}: [{rule_name}] forbidden token detected")
    for rule_name, pat in SECRET_PATTERNS:
        if pat.search(text):
            violations.append(f"{label}: [{rule_name}] possible secret pattern detected")
    return violations


def check_git_commits(root: Path = ROOT) -> list[str]:
    violations: list[str] = []
    proc = subprocess.run(
        ["git", "log", "--format=%H %s%n%b"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout:
        violations.extend(scan_text("git_commit_log", proc.stdout))
    return violations


def run_hygiene_check(root: Path = ROOT) -> list[str]:
    violations: list[str] = []
    for path in iter_project_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(root).as_posix()
        violations.extend(scan_text(rel, text))
    violations.extend(check_git_commits(root))
    return violations


def main() -> int:
    violations = run_hygiene_check()
    if violations:
        print(f"HYGIENE FAIL: {len(violations)} violation(s) found:")
        for v in violations:
            print(f"  - {v}")
        return 1
    print("HYGIENE PASS: 0 violations across all project files and git commit messages.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
