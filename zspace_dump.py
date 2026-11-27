"""Dump one ZSpace directory tree as JSON.

Run this file with the interpreter that has ``zspace-cli`` installed
(``ZSPACE_PYTHON`` on this machine). The main scanner stays dependency-free
and shells out to this helper, so a missing NAS client only disables one
source instead of the whole index.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque


def dump(root: str, depth: int, limit: int) -> dict:
    from zspace_cli import ZSpaceClient

    entries: list[dict] = []
    errors: list[str] = []
    # Breadth-first: shallow folders are captured before a large media tree
    # can consume the entry budget.
    queue: deque[tuple[str, int]] = deque([(root, depth)])

    with ZSpaceClient() as client:
        while queue and len(entries) < limit:
            path, remaining = queue.popleft()
            try:
                items = client.ls(path)
            except Exception as exc:  # noqa: BLE001 - report and keep walking
                errors.append(f"{path}: {type(exc).__name__}: {exc}")
                continue
            for item in items:
                if len(entries) >= limit:
                    break
                entries.append(
                    {
                        "name": item.name,
                        "path": item.path,
                        "is_dir": bool(item.is_dir),
                        "size": int(item.size or 0),
                        "mtime": str(item.modify_time or ""),
                    }
                )
                if item.is_dir and remaining > 0:
                    queue.append((item.path, remaining - 1))

    return {
        "root": root,
        "depth": depth,
        "limit": limit,
        "entries": entries,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/public")
    parser.add_argument("--depth", type=int, default=2)
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    try:
        payload = dump(args.root, args.depth, args.limit)
    except Exception as exc:  # noqa: BLE001
        payload = {
            "root": args.root,
            "depth": args.depth,
            "limit": args.limit,
            "entries": [],
            "errors": [f"{type(exc).__name__}: {exc}"],
        }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
