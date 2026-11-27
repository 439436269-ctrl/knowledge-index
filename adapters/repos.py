"""Index git repositories under configured roots (metadata only)."""

from __future__ import annotations

import os
import re
import subprocess
from urllib.parse import urlsplit

from .base import clean_summary, even_sample, expand_path, make_entry

PRUNE_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".cache",
    "dist",
    "build",
}


def _git(path: str, *args: str, timeout: int = 15) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", path, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def find_repos(root: str, max_depth: int) -> list[str]:
    found: list[str] = []
    if not os.path.isdir(root):
        return found
    for dirpath, dirnames, _filenames in os.walk(root):
        relative = os.path.relpath(dirpath, root)
        depth = 0 if relative == "." else relative.count(os.sep) + 1
        if depth > max_depth:
            dirnames[:] = []
            continue
        if os.path.exists(os.path.join(dirpath, ".git")):
            found.append(dirpath)
        dirnames[:] = sorted(d for d in dirnames if d not in PRUNE_DIRS)
    return found


def web_url(remote: str | None) -> str | None:
    """Turn a git remote into a credential-free https URL."""
    if not remote:
        return None
    remote = remote.strip()
    if remote.startswith("git@"):
        host, _, path = remote[4:].partition(":")
    else:
        parts = urlsplit(remote)
        if parts.scheme not in ("http", "https", "ssh", "git") or not parts.hostname:
            return None
        host, path = parts.hostname, parts.path
    path = path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not path.startswith("/"):
        path = "/" + path
    if not host or path == "/":
        return None
    return f"https://{host}{path}"


def _readme_summary(repo: str) -> str:
    for name in ("README.md", "readme.md", "README.MD", "README"):
        path = os.path.join(repo, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as handle:
                text = handle.read(12000)
        except OSError:
            continue
        text = re.sub(r"(?s)^---.*?---\s*", "", text, count=1).strip()
        heading = re.search(r"(?m)^#\s+(.+)$", text)
        title = heading.group(1).strip() if heading else ""
        # First paragraph that is not a heading / badge / list.
        paragraph = ""
        for block in re.split(r"\n\s*\n", re.sub(r"(?m)^#.*$", "", text)):
            line = block.strip()
            if not line or line.startswith(("!", "[!", "<", "|", "-", "*")):
                continue
            line = re.sub(r"^[>\s]+", "", line)
            line = re.sub(r"(?m)^\s*>\s?", "", line)
            line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)
            line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
            line = line.replace("**", "").replace("`", "").strip()
            if not line:
                continue
            paragraph = re.sub(r"\s+", " ", line)
            break
        summary = " · ".join(part for part in (title, paragraph) if part)
        return clean_summary(summary, 180)
    return ""


def collect(settings: dict) -> tuple[list[dict], list[str], dict]:
    roots = [expand_path(p) for p in settings.get("roots", [])]
    max_depth = int(settings.get("max_depth", 1))
    entries: list[dict] = []
    errors: list[str] = []
    seen: set[str] = set()

    for root in roots:
        for repo in sorted(find_repos(root, max_depth)):
            real = os.path.normcase(os.path.realpath(repo))
            if real in seen:
                continue
            seen.add(real)
            remote = _git(repo, "remote", "get-url", "origin")
            branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
            last = _git(repo, "log", "-1", "--format=%cI%x09%s")
            updated_at = None
            subject = ""
            if last:
                parts = last.split("\t", 1)
                updated_at = parts[0] or None
                subject = parts[1] if len(parts) > 1 else ""
            url = web_url(remote)
            host = urlsplit(url).hostname if url else None
            summary = _readme_summary(repo) or clean_summary(subject, 160)
            entries.append(
                make_entry(
                    "repos",
                    "repo",
                    os.path.basename(repo),
                    repo,
                    summary=summary,
                    tags=[tag for tag in (host, branch, "local" if not remote else None) if tag],
                    url=url,
                    updated_at=updated_at,
                    extra={
                        "remote": remote,
                        "branch": branch,
                        "last_commit": subject,
                    },
                )
            )

    available = len(entries)
    if settings.get("sample"):
        entries = even_sample(entries, int(settings["sample"]))
    return entries, errors, {"available": available, "roots": roots}
