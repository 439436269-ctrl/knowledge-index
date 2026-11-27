"""Index ordinary local documents (metadata + headings only)."""

from __future__ import annotations

import os
import re

from .base import even_sample, expand_path, iso_from_mtime, make_entry

EXCLUDE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    "sessions",
    "session-handoff",
    "profiles",
    "state",
    "logs",
    "cache",
    "caches",
    "tmp",
    "temp",
    "worktrees",
    "backups",
    "plugins",
    "blobs",
    ".cache",
}

# Never index credential-looking filenames, even if they match an extension.
DENY_FILENAME_PARTS = ("secret", "credential", "password", "cookie", "id_rsa")
DENY_FILENAMES = {"keys.env", ".env", ".credentials.yaml"}


def _heading(path: str) -> str:
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            head = handle.read(4096)
    except OSError:
        return ""
    match = re.search(r"(?m)^#\s+(.+)$", head)
    return match.group(1).strip() if match else ""


def _is_denied(path: str) -> bool:
    name = os.path.basename(path).lower()
    if name in DENY_FILENAMES:
        return True
    if any(part in name for part in DENY_FILENAME_PARTS):
        return True
    return ".secrets" in path.replace("\\", "/").lower().split("/")


def collect(settings: dict) -> tuple[list[dict], list[str], dict]:
    roots = settings.get("roots") or []
    extensions = {
        str(ext).lower()
        for ext in settings.get(
            "include_ext", [".md", ".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".html"]
        )
    }
    max_size = int(settings.get("max_size_mb", 8)) * 1024 * 1024
    max_entries = int(settings.get("max_entries", 5000))
    entries: list[dict] = []
    errors: list[str] = []
    scanned = 0

    for root in roots:
        base = expand_path(root.get("path", ""))
        label = root.get("label") or os.path.basename(base)
        max_depth = int(root.get("depth", 2))
        if not os.path.isdir(base):
            errors.append(f"root not found: {base}")
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            relative = os.path.relpath(dirpath, base)
            level = 0 if relative == "." else relative.count(os.sep) + 1
            if level > max_depth:
                dirnames[:] = []
                continue
            dirnames[:] = [
                name
                for name in sorted(dirnames)
                if name not in EXCLUDE_DIRS and not name.startswith(".")
            ]
            for filename in sorted(filenames):
                if len(entries) >= max_entries:
                    break
                extension = os.path.splitext(filename)[1].lower()
                if extension not in extensions:
                    continue
                path = os.path.join(dirpath, filename)
                if _is_denied(path):
                    continue
                try:
                    size = os.path.getsize(path)
                except OSError:
                    continue
                scanned += 1
                if size == 0:
                    continue
                if size > max_size:
                    errors.append(f"skipped large file: {path}")
                    continue
                stem = os.path.splitext(filename)[0]
                heading = _heading(path) if extension in (".md", ".txt") else ""
                path_parts = path.replace("\\", "/").lower().split("/")
                kind = (
                    "rule"
                    if filename.lower() == "agents.md" or "rules" in path_parts
                    else "local_doc"
                )
                entries.append(
                    make_entry(
                        "local",
                        kind,
                        stem,
                        path,
                        summary=heading,
                        tags=[label, extension.lstrip(".")],
                        updated_at=iso_from_mtime(path),
                        size=size,
                        extra={"root": label, "ext": extension},
                    )
                )

    available = len(entries)
    meta = {"available": available, "scanned": scanned, "roots": [r.get("path") for r in roots]}
    if settings.get("sample"):
        entries = even_sample(entries, int(settings["sample"]))
    return entries, errors, meta
