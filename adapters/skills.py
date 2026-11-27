"""Index the local skill library (``~/.agents/skills``)."""

from __future__ import annotations

import json
import os

from .base import (
    clean_summary,
    even_sample,
    expand_path,
    iso_from_mtime,
    make_entry,
    parse_frontmatter,
)

SCRIPT_EXTENSIONS = {".py", ".mjs", ".js", ".ts", ".ps1", ".sh", ".bat", ".cmd"}


def load_domains(registry_dir: str | None) -> dict[str, str]:
    """Read the existing registry's domain map so the index reuses it."""
    if not registry_dir:
        return {}
    path = os.path.join(expand_path(registry_dir), "domains.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    definitions = data.get("domainDefs", {})
    mapping = data.get("map", {})
    names = {
        domain_id: (info or {}).get("name", domain_id)
        for domain_id, info in definitions.items()
    }
    return {
        skill: names.get(domain_id, domain_id)
        for skill, domain_id in mapping.items()
    }


def _has_scripts(directory: str, cap: int = 2000) -> bool:
    seen = 0
    for _root, _dirs, files in os.walk(directory):
        for name in files:
            seen += 1
            if os.path.splitext(name)[1].lower() in SCRIPT_EXTENSIONS:
                return True
            if seen >= cap:
                return False
    return False


def collect(settings: dict) -> tuple[list[dict], list[str], dict]:
    root = expand_path(settings.get("root", "~/.agents/skills"))
    domains = load_domains(settings.get("registry_dir"))
    entries: list[dict] = []
    errors: list[str] = []
    if not os.path.isdir(root):
        return [], [f"skills root not found: {root}"], {"available": 0, "root": root}

    for directory in sorted(os.listdir(root)):
        skill_dir = os.path.join(root, directory)
        skill_file = os.path.join(skill_dir, "SKILL.md")
        if not os.path.isfile(skill_file):
            continue
        try:
            with open(skill_file, encoding="utf-8-sig", errors="replace") as handle:
                text = handle.read()
        except OSError as exc:
            errors.append(f"{directory}: {exc}")
            continue
        front = parse_frontmatter(text)
        name = front.get("name") or directory
        domain = domains.get(name) or domains.get(directory)
        has_scripts = _has_scripts(skill_dir)
        tags = [tag for tag in (domain, "scripts" if has_scripts else None) if tag]
        entries.append(
            make_entry(
                "skills",
                "skill",
                name,
                skill_dir,
                summary=clean_summary(front.get("description", "")),
                tags=tags,
                updated_at=iso_from_mtime(skill_file),
                extra={
                    "dir": directory,
                    "domain": domain,
                    "has_scripts": has_scripts,
                },
            )
        )

    available = len(entries)
    if settings.get("sample"):
        entries = even_sample(entries, int(settings["sample"]))
    return entries, errors, {"available": available, "root": root}
