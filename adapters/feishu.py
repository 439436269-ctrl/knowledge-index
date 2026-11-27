"""Index Feishu wiki nodes and bitable apps through lark-cli (read-only)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time

from .base import even_sample, expand_path, make_entry

WIKI_URL = "https://my.feishu.cn/wiki/{}"
BASE_URL = "https://my.feishu.cn/base/{}"


def _resolve_lark(executable: str) -> list[str]:
    """Prefer the real lark-cli executable over the .cmd shim.

    A .cmd wrapper starts a child process; killing the wrapper on timeout can
    leave the child holding the pipe. The real ``lark-cli.exe`` is a single
    process and can be terminated reliably.
    """
    if executable and os.path.isfile(executable):
        return [executable]
    found = shutil.which(executable) if executable else None
    if found and not found.lower().endswith((".cmd", ".bat")):
        return [found]
    node = shutil.which("node")
    if node:
        candidate = os.path.join(
            os.path.dirname(node),
            "node_modules",
            "@larksuite",
            "cli",
            "bin",
            "lark-cli.exe",
        )
        if os.path.isfile(candidate):
            return [candidate]
    if found:
        return [found]
    raise RuntimeError(f"lark-cli not found: {executable}")


def _run_lark(settings: dict, args: list[str], timeout: int = 25) -> dict:
    """Run lark-cli once, retrying a single transient timeout."""
    last_error: RuntimeError | None = None
    for attempt in range(2):
        try:
            return _run_lark_once(settings, args, timeout)
        except RuntimeError as exc:
            last_error = exc
            if "timed out" not in str(exc) or attempt == 1:
                raise
            time.sleep(1.5)
    raise last_error or RuntimeError("lark-cli failed")


def _run_lark_once(settings: dict, args: list[str], timeout: int) -> dict:
    command = _resolve_lark(settings.get("lark_cli") or "lark-cli")
    env = os.environ.copy()
    config_dir = settings.get("lark_config_dir")
    if config_dir:
        env["LARKSUITE_CLI_CONFIG_DIR"] = expand_path(config_dir)
    try:
        proc = subprocess.Popen(
            [*command, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except OSError as exc:
        raise RuntimeError(f"lark-cli failed to start: {exc}") from exc
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Kill the whole tree: a shim may have started a child that still holds
        # the pipe open after the direct process is gone.
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            proc.kill()
        except OSError:
            pass
        raise RuntimeError(f"lark-cli timed out after {timeout}s: {' '.join(args[:4])}")
    if proc.returncode != 0:
        detail = (stderr or stdout or "").strip().splitlines()
        raise RuntimeError(
            f"lark-cli exited {proc.returncode}: {detail[-1] if detail else 'no output'}"
        )
    try:
        payload = json.loads(stdout)
    except ValueError as exc:
        raise RuntimeError(f"lark-cli returned non-JSON output: {exc}") from exc
    if not payload.get("ok", False):
        error = payload.get("error", {})
        raise RuntimeError(
            "lark-cli error: "
            + str(error.get("message") or error.get("code") or "unknown error")
        )
    return payload


def _api(settings: dict, path: str, params: dict | None = None) -> dict:
    args = ["api", "GET", path, "--json"]
    if params:
        args += ["--params", json.dumps(params, ensure_ascii=False)]
    return _run_lark(settings, args)


def _nodes(settings: dict, space_id: str, parent_token: str | None, cap: int) -> list[dict]:
    """Walk one level of a wiki space, following page tokens."""
    nodes: list[dict] = []
    token: str | None = None
    page = 0
    while len(nodes) < cap and page < 10:
        args = [
            "wiki",
            "+node-list",
            "--space-id",
            space_id,
            "--page-size",
            "50",
            "--json",
        ]
        if parent_token:
            args += ["--parent-node-token", parent_token]
        if token:
            args += ["--page-token", token]
        payload = _run_lark(settings, args)
        data = payload.get("data", {})
        nodes.extend(data.get("nodes") or [])
        page += 1
        token = data.get("page_token") or None
        if not data.get("has_more") or not token:
            break
        time.sleep(float(settings.get("delay_s", 0.12)))
    return nodes[:cap]


def collect(settings: dict) -> tuple[list[dict], list[str], dict]:
    entries: list[dict] = []
    errors: list[str] = []
    max_nodes = int(settings.get("max_nodes_per_space", 200))
    depth = int(settings.get("node_depth", 2))
    delay = float(settings.get("delay_s", 0.12))
    selected = set(settings.get("spaces") or [])
    meta: dict = {"spaces": 0, "nodes": 0}

    try:
        payload = _run_lark(settings, ["wiki", "+space-list", "--json"])
    except RuntimeError as exc:
        return [], [f"wiki spaces: {exc}"], meta

    spaces = payload.get("data", {}).get("spaces") or []
    if selected:
        spaces = [space for space in spaces if space.get("space_id") in selected]
    meta["spaces"] = len(spaces)

    for space in spaces:
        space_id = space.get("space_id")
        space_name = space.get("name") or space_id
        if not space_id:
            continue
        count_before = len(entries)

        def walk(parent: str | None, remaining: int) -> None:
            if len(entries) - count_before >= max_nodes:
                return
            nodes = _nodes(settings, space_id, parent, max_nodes - (len(entries) - count_before))
            for node in nodes:
                if len(entries) - count_before >= max_nodes:
                    return
                title = node.get("title") or "(untitled)"
                token = node.get("node_token")
                obj_type = node.get("obj_type") or node.get("node_type") or "doc"
                entries.append(
                    make_entry(
                        "feishu",
                        "wiki_doc",
                        title,
                        WIKI_URL.format(token) if token else f"feishu://{space_id}/{title}",
                        summary=f"{space_name} · {obj_type}",
                        tags=[space_name, obj_type],
                        url=WIKI_URL.format(token) if token else None,
                        extra={
                            "space_id": space_id,
                            "space_name": space_name,
                            "node_token": token,
                            "obj_token": node.get("obj_token"),
                            "obj_type": obj_type,
                            "parent_node_token": node.get("parent_node_token"),
                        },
                    )
                )
                time.sleep(delay)
                if node.get("has_child") and remaining > 1:
                    walk(token, remaining - 1)

        try:
            walk(None, depth)
        except RuntimeError as exc:
            errors.append(f"{space_name}: {exc}")

    meta["nodes"] = len(entries)

    for token in settings.get("bitable_tokens") or []:
        try:
            payload = _api(settings, f"/open-apis/bitable/v1/apps/{token}")
            app = payload.get("data", {}).get("app", {})
            name = app.get("name") or token
            table_payload = _api(
                settings,
                f"/open-apis/bitable/v1/apps/{token}/tables",
                {"page_size": 1},
            )
            total = table_payload.get("data", {}).get("total", 0)
            entries.append(
                make_entry(
                    "feishu",
                    "bitable",
                    name,
                    BASE_URL.format(token),
                    summary=f"多维表格 · {total} 张表",
                    tags=["多维表格"],
                    url=BASE_URL.format(token),
                    extra={"app_token": token, "tables": total},
                )
            )
            time.sleep(delay)
        except RuntimeError as exc:
            errors.append(f"bitable {token}: {exc}")

    available = len(entries)
    meta["available"] = available
    if settings.get("sample"):
        entries = even_sample(entries, int(settings["sample"]))
    return entries, errors, meta
