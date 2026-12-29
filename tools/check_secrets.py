#!/usr/bin/env python3
"""Scan staged/tracked files for secrets that must not enter this public repo.

Usage:
    python tools/check_secrets.py            # scan tracked files
    python tools/check_secrets.py --staged   # scan staged files only (pre-commit)

Exit code 0 = clean, 1 = findings. No third-party dependencies.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules"}
SKIP_FILES = {".githooks/pre-commit", "tools/check_secrets.py", "docs/security.md"}
TEXT_EXT = {".yaml", ".yml", ".md", ".txt", ".json", ".sh", ".py", ".ini", ".conf", ""}

PATTERNS = [
    ("credential-key", re.compile(
        r"""(?i)\b(?:password|passwd|uuid|secret|token|api_access_token|authorization)\s*[:=]\s*["']?[A-Za-z0-9_\-+/=]{8,}""")),
    ("share-url-token", re.compile(r"""https?://[^\s"'<>]+/[^\s"'<>]*[?&](?:token|key)=[A-Za-z0-9_\-]{6,}""")),
    ("private-ipv4", re.compile(
        r"""\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b""")),
    ("node-server-key", re.compile(r"""(?m)^\s*-?\s*(?:server|uuid|password|cipher|sni)\s*:\s*\S""")),
]


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True)
    return [line for line in out.stdout.splitlines() if line.strip()]


def collect_files(staged: bool) -> list[str]:
    if staged:
        return git("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    return git("ls-files")


def scan_file(rel: str) -> list[str]:
    path = ROOT / rel
    if not path.is_file() or path.suffix.lower() not in TEXT_EXT:
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    findings = []
    for name, rx in PATTERNS:
        for m in rx.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            snippet = m.group(0).strip()
            if len(snippet) > 60:
                snippet = snippet[:57] + "..."
            findings.append(f"{rel}:{line_no}: [{name}] {snippet}")
    # Template guard: templates/*.yaml must keep proxies as an empty placeholder.
    if rel.startswith("templates/") and rel.endswith((".yaml", ".yml")):
        m = re.search(r"""(?m)^proxies:\s*(.*)$""", text)
        if m and m.group(1).strip() not in ("[]", ""):
            findings.append(f"{rel}: [proxies-not-empty] templates must keep 'proxies: []' as placeholder")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staged", action="store_true", help="scan staged files only")
    args = parser.parse_args()

    files = [f for f in collect_files(args.staged) if f not in SKIP_FILES and Path(f).parts[0] not in SKIP_DIRS]
    findings: list[str] = []
    for rel in files:
        findings.extend(scan_file(rel))

    if findings:
        print("Potential secrets / policy violations found:")
        for line in findings:
            print("  " + line)
        return 1
    print(f"check_secrets: clean ({len(files)} file(s) scanned)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
