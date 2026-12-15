#!/usr/bin/env python3
"""Repository hygiene check: fails if files that may contain secrets or
personal data are tracked, or if their contents look like credentials.

Runs on `git ls-files` when a git checkout exists, otherwise on the working
tree with the usual ignored directories skipped. Used locally and in CI.

Exit code 0 = clean, 1 = findings (printed without the matched secret value).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Files that must never be tracked, whatever their content.
FORBIDDEN_NAMES = [
    re.compile(r"(^|/)\.env$"),
    re.compile(r"(^|/)\.env\.(?!example$).+"),
    re.compile(r"(^|/)secrets\.ya?ml$"),
    re.compile(r"(^|/)(vault\.json|vault\.pw|token)$"),
    re.compile(r"\.pw$"),
    re.compile(r"\.(db|sqlite3?|log)$"),
    re.compile(r"(^|/)data/(?!\.gitkeep$)"),
    re.compile(r"(^|/)session-sidecar/data/"),
    re.compile(r"(^|/)config/(permissions|groups)\.ya?ml$"),
    re.compile(r"(^|/)(node_modules|__pycache__)/"),
    re.compile(r"\.(pem|key|p12|pfx)$"),
]

# Patterns that indicate credential material inside text files.
SESSION_ID = re.compile(r"(?<![0-9a-fA-F])(05|03|00)([0-9a-f]{64})(?![0-9a-fA-F])")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
SECRET_ASSIGN = re.compile(
    r"(?i)\b(token|secret|password|passwd|api[_-]?key|mnemonic|recovery[_-]?phrase)\b"
    r"\s*[:=]\s*(?:(['\"])([^'\"]{12,})\2|([A-Za-z0-9+/=_-]{20,}))"
)
PHRASE = re.compile(r"(?:\b[a-z]{3,8}\b[ \t]+){11}\b[a-z]{3,8}\b")
PLACEHOLDER = re.compile(r"(?i)(<|\.\.\.|xxx|changeme|example|your[_-]|dummy|placeholder)")
TEXT_SUFFIXES = {".py", ".ts", ".js", ".mjs", ".json", ".yml", ".yaml", ".md", ".txt", ".sh", ".cfg", ".ini", ".toml", ""}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        return [ROOT / p for p in out if (ROOT / p).is_file()]
    except (subprocess.CalledProcessError, FileNotFoundError):
        files = []
        for path in ROOT.rglob("*"):
            if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
                continue
            if path.is_file():
                files.append(path)
        return files


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def high_entropy(hex_part: str) -> bool:
    # Documentation and tests use repeated patterns such as "ab" * 32; real keys
    # use many distinct hex digits.
    return len(set(hex_part.lower())) >= 8


def check_file(path: Path) -> list[str]:
    findings: list[str] = []
    name = rel(path)
    for pattern in FORBIDDEN_NAMES:
        if pattern.search(name):
            findings.append(f"{name}: forbidden file (secrets/personal data/local state)")
            return findings
    if path.suffix not in TEXT_SUFFIXES and path.name not in {"Dockerfile", "Makefile"}:
        return findings
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return findings

    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in SESSION_ID.finditer(line):
            if high_entropy(match.group(2)):
                findings.append(f"{name}:{lineno}: looks like a real Session ID (66 hex chars)")
        if PRIVATE_KEY.search(line):
            findings.append(f"{name}:{lineno}: private key block")
        for match in SECRET_ASSIGN.finditer(line):
            value = match.group(3) or match.group(4) or ""
            if PLACEHOLDER.search(value) or value.lower() in {"true", "false", "none", "null"}:
                continue
            # shell/env expansions and references are not literals
            if "$" in value or value.startswith(("os.environ", "process.env", "getenv")):
                continue
            findings.append(f"{name}:{lineno}: literal value assigned to '{match.group(1)}'")
        if PHRASE.search(line) and re.search(r"(?i)mnemonic|recovery|seed phrase|recovery password", line):
            findings.append(f"{name}:{lineno}: possible recovery phrase (13 plain words on one line)")
    return findings


def main() -> int:
    findings: list[str] = []
    for path in sorted(tracked_files()):
        findings.extend(check_file(path))
    if findings:
        print("Hygiene check FAILED:")
        for item in findings:
            print(f"  - {item}")
        return 1
    print(f"Hygiene check passed ({len(tracked_files())} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
