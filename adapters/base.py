"""Shared helpers for the knowledge-index adapters.

The index is deliberately metadata-only: an entry says *what* a thing is and
*where* it lives, never the body of a document or a credential value.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime

# Canonical display order and labels. Keep this in one place so the renderer,
# the manifest and the tests agree.
SOURCE_ORDER = ["skills", "repos", "feishu", "zspace", "local"]
SOURCE_LABELS = {
    "skills": "技能库",
    "repos": "仓库",
    "feishu": "飞书",
    "zspace": "极空间",
    "local": "本地文件",
}


def expand_path(value: str) -> str:
    """Expand ``~`` and environment variables, then make the path absolute."""
    return os.path.abspath(os.path.expandvars(os.path.expanduser(str(value))))


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def iso_from_epoch(value) -> str | None:
    """Convert a NAS/Unix epoch (string or number) to a local ISO timestamp."""
    try:
        ts = int(float(value))
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def iso_from_mtime(path: str) -> str | None:
    try:
        ts = os.path.getmtime(path)
    except OSError:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def normalize_key(text: str) -> str:
    """Stable, case-insensitive key for ID generation (Windows-friendly)."""
    return str(text).replace("\\", "/").strip().lower()


def make_entry(
    source: str,
    kind: str,
    title: str,
    locator: str,
    *,
    summary: str = "",
    tags=None,
    url: str | None = None,
    updated_at: str | None = None,
    size: int | None = None,
    extra=None,
) -> dict:
    """Build one normalized index entry.

    ``locator`` is the stable identity: an absolute path, a NAS path, or a
    Feishu node token URL. Titles may change; the locator should not.
    """
    digest = hashlib.sha1(normalize_key(locator).encode("utf-8")).hexdigest()[:12]
    return {
        "id": f"{source}:{digest}",
        "source": source,
        "kind": kind,
        "title": (title or "").strip() or "(untitled)",
        "summary": (summary or "").strip(),
        "locator": str(locator),
        "url": url,
        "tags": [str(t) for t in (tags or []) if t],
        "updated_at": updated_at,
        "size": size,
        "content_hash": hashlib.sha1(
            f"{title}|{locator}|{size}|{updated_at}".encode("utf-8")
        ).hexdigest()[:16],
        "extra": dict(extra or {}),
    }


def clean_summary(text: str, limit: int = 160) -> str:
    """Collapse whitespace and drop the English "Use when" trigger tail."""
    s = re.sub(r"\s+", " ", text or "").strip()
    s = re.sub(r"^(?:Use when|Use this when)\s+", "", s, flags=re.IGNORECASE)
    s = re.split(r"\bUse when\b|\bUse this when\b|\bDo NOT use\b|\bDo not use\b", s)[0]
    s = s.strip().rstrip("。.;； ")
    if limit and len(s) > limit:
        s = s[:limit].rstrip() + "…"
    return s


def parse_frontmatter(text: str) -> dict:
    """A tiny YAML front-matter reader for SKILL.md.

    Supports ``key: value`` and folded/literal blocks (``>``, ``|``). We do not
    need the full YAML grammar, and avoiding a dependency keeps the scanner
    runnable with the stock Python on this machine.
    """
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}

    data: dict[str, str] = {}
    key: str | None = None
    buf: list[str] = []

    def flush() -> None:
        nonlocal key, buf
        if key:
            extra = " ".join(part.strip() for part in buf).strip()
            if extra:
                data[key] = (data.get(key, "") + " " + extra).strip()
            elif key not in data:
                data[key] = ""
            data[key] = data[key].strip("\"'")
        key = None
        buf = []

    for line in lines[1:end]:
        match = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if match:
            flush()
            name, rest = match.group(1), match.group(2).strip()
            key = name
            if rest not in ("", ">", ">-", "|", "|-"):
                data[name] = rest.strip("\"'")
        elif key and line.strip():
            # YAML plain scalars may continue on indented lines; several
            # SKILL.md files use that style for multi-line descriptions.
            buf.append(line)
    flush()
    return data


def even_sample(items: list, limit: int) -> list:
    """Pick at most ``limit`` items spread evenly across the input order.

    Deterministic: identical input and limit always produce the same sample.
    This is what makes the "a little from each location" sample reproducible
    instead of "whatever happened to be first".
    """
    if limit <= 0 or len(items) <= limit:
        return list(items)
    if limit == 1:
        return [items[0]]
    n = len(items)
    picked: set[int] = set()
    for i in range(limit):
        picked.add(round(i * (n - 1) / (limit - 1)))
    # Rounding can collide for tiny n; fill from the front until complete.
    for i in range(n):
        if len(picked) >= limit:
            break
        picked.add(i)
    return [items[i] for i in sorted(picked)]
