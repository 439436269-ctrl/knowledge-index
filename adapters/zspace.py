"""Index the ZSpace NAS through the desktop-client SDK (metadata only)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile

from .base import even_sample, expand_path, iso_from_epoch, make_entry

DEFAULT_SKIP_DIR_NAMES = {
    "图片",
    "相册",
    "电影",
    "电视剧",
    "影视",
    "家庭影院",
    "影音",
    "影石X5",
    "大疆360",
    "音乐",
}


DEFAULT_SKIP_DIR_KEYWORDS = (
    "图片",
    "相册",
    "影像",
    "录音",
    "视频",
    "电影",
    "电视剧",
    "影视",
    "音乐",
    "听力",
    "相机",
    "素材",
    "账号",
    "密码",
    "凭据",
    "密钥",
    "备份",
    "secret",
    "token",
    "credential",
)


def _under_skipped(path: str, names: set[str], keywords: tuple[str, ...]) -> bool:
    segments = path.replace("\\", "/").split("/")
    for segment in segments:
        if segment in names:
            return True
        lowered = segment.lower()
        if any(keyword.lower() in lowered for keyword in keywords):
            return True
    return False


DEFAULT_EXCLUDE_EXT = {
    ".jpg",
    ".jpeg",
    ".png",
    ".heic",
    ".gif",
    ".bmp",
    ".webp",
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".insv",
    ".lrv",
    ".mp3",
    ".wav",
    ".flac",
    ".db",
    ".db-wal",
    ".db-shm",
    ".thumb",
    ".dat",
    ".crc",
}


def collect(settings: dict) -> tuple[list[dict], list[str], dict]:
    python = settings.get("python") or os.environ.get("ZSPACE_PYTHON", "")
    python = expand_path(python) if python else ""
    root = settings.get("root", "/public")
    depth = int(settings.get("depth", 2))
    max_entries = int(settings.get("max_entries", 500))
    exclude = {str(x).lower() for x in settings.get("exclude_ext", DEFAULT_EXCLUDE_EXT)}
    meta: dict = {"root": root, "depth": depth}
    helper = os.path.join(os.path.dirname(os.path.dirname(__file__)), "zspace_dump.py")

    if not python or not os.path.isfile(python):
        return [], [f"ZSPACE python not found: {python or '(unset)'}"], meta

    handle, temp_path = tempfile.mkstemp(prefix="ki-zspace-", suffix=".json")
    os.close(handle)
    try:
        try:
            proc = subprocess.run(
                [
                    python,
                    helper,
                    "--root",
                    root,
                    "--depth",
                    str(depth),
                    "--limit",
                    str(max_entries),
                    "--out",
                    temp_path,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=240,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return [], [f"zspace dump failed: {exc}"], meta
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            return [], [f"zspace helper exited {proc.returncode}: {detail[-1] if detail else ''}"], meta
        try:
            with open(temp_path, encoding="utf-8") as stream:
                payload = json.load(stream)
        except (OSError, ValueError) as exc:
            return [], [f"zspace dump unreadable: {exc}"], meta
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass

    errors = list(payload.get("errors") or [])
    entries: list[dict] = []
    scanned = len(payload.get("entries") or [])
    skip_names = set(settings.get("skip_dir_names", DEFAULT_SKIP_DIR_NAMES))
    skip_keywords = tuple(
        settings.get("skip_dir_keywords", DEFAULT_SKIP_DIR_KEYWORDS)
    )
    skipped = 0
    for item in payload.get("entries") or []:
        name = item.get("name") or "(untitled)"
        path = item.get("path") or name
        extension = os.path.splitext(name)[1].lower()
        if _under_skipped(path, skip_names, skip_keywords) or extension in exclude:
            skipped += 1
            continue
        kind = "nas_dir" if item.get("is_dir") else "nas_file"
        entries.append(
            make_entry(
                "zspace",
                kind,
                name,
                path,
                summary="目录" if item.get("is_dir") else f"{extension or '文件'}",
                tags=["目录" if item.get("is_dir") else (extension or "文件")],
                updated_at=iso_from_epoch(item.get("mtime")),
                size=int(item.get("size") or 0),
                extra={"is_dir": bool(item.get("is_dir")), "root": root},
            )
        )

    available = len(entries)
    meta.update(
        {
            "available": available,
            "scanned": scanned,
            "skipped": skipped,
            "limit_hit": scanned >= max_entries,
        }
    )
    if settings.get("sample"):
        entries = even_sample(entries, int(settings["sample"]))
    return entries, errors, meta
