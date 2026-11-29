"""Dashboard 聚合：本地模型服务、会话、磁盘、快捷入口。

本模块只读，不依赖 knowledge-index 的检索逻辑；由 serve-index.py 挂到 /api/overview 等路由。
本机相关路径全部走配置：优先 `hub.machine.json`（gitignore），其次环境变量，最后是通用默认值。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("HUB_CONFIG") or os.path.join(ROOT, "hub.machine.json")
PORT_ROW = re.compile(r"^\|\s*\**(\d{4})\**\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|")
SPEED_ROW = re.compile(r"^\|\s*\**([^|]+?)\**\s*\|\s*`?([^|`]+)`?\s*/\s*\**([\d.]+)\s*GiB\**\s*\|")

DEFAULTS = {
    "manifest": os.path.expanduser("~/models/MANIFEST.md"),
    "sessions": os.path.join(os.environ.get("DSH_HOME", os.path.expanduser("~/.dsh")), "sessions"),
    "disk_roots": [],
    "bookmarks": [
        {"name": "DeepSeek 平台", "url": "https://platform.deepseek.com/", "tag": "云端"},
        {"name": "GitHub", "url": "https://github.com/439436269-ctrl", "tag": "代码"},
    ],
}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    except (OSError, ValueError):
        pass
    return cfg


def port_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def parse_ports(text: str):
    models = []
    seen = set()
    for line in text.splitlines():
        match = PORT_ROW.match(line)
        if not match:
            continue
        port = int(match.group(1))
        if port in seen:
            continue
        seen.add(port)
        models.append({
            "port": port,
            "name": match.group(2).replace("**", "").strip(),
            "script": match.group(3).replace("`", "").replace("**", "").strip(),
            "runtime": match.group(4).replace("**", "").strip(),
        })
    models.sort(key=lambda m: m["port"])
    return models


def parse_speeds(text: str):
    speeds = {}
    for line in text.splitlines():
        match = SPEED_ROW.search(line)
        if not match:
            continue
        name = match.group(1).replace("**", "").strip()
        try:
            speeds[name] = float(match.group(3))
        except ValueError:
            pass
    return speeds


def load_models(cfg: dict):
    text = _read(cfg["manifest"])
    models = parse_ports(text)
    speeds = parse_speeds(text)
    with ThreadPoolExecutor(max_workers=16) as pool:
        states = list(pool.map(lambda m: port_open(m["port"]), models))
    for model, running in zip(models, states):
        model["running"] = running
        model["speed"] = None
        for key, value in speeds.items():
            flat = key.replace(" ", "")
            if flat in model["name"].replace(" ", "") or model["name"].replace(" ", "") in flat:
                model["speed"] = value
                break
    return models


def load_sessions(cfg: dict, limit=8):
    sessions = cfg["sessions"]
    if not os.path.isdir(sessions):
        return []
    rows = []
    for workspace in os.listdir(sessions):
        wpath = os.path.join(sessions, workspace)
        if not os.path.isdir(wpath):
            continue
        for name in os.listdir(wpath):
            spath = os.path.join(wpath, name)
            if not os.path.isdir(spath):
                continue
            if not any(f.startswith("session") for f in os.listdir(spath)):
                continue
            try:
                mtime = os.path.getmtime(spath)
            except OSError:
                continue
            rows.append({"workspace": workspace.strip("-"), "name": name, "mtime": mtime})
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    out = []
    for row in rows[:limit]:
        out.append({
            "workspace": row["workspace"] or "default",
            "name": row["name"].replace("session-", "")[:8],
            "updated_at": datetime.fromtimestamp(row["mtime"]).isoformat(timespec="seconds"),
        })
    return out


def disk_info(cfg: dict):
    out = []
    for root in cfg.get("disk_roots", []):
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        out.append({
            "root": root.rstrip("\\/"),
            "total_gib": round(usage.total / 2**30, 1),
            "free_gib": round(usage.free / 2**30, 1),
            "used_pct": round(usage.used / usage.total * 100, 1),
        })
    return out


def _ip_key(ip: str):
    try:
        return tuple(int(part) for part in (ip or "").split("."))
    except ValueError:
        return (999, 999, 999, 999)


def load_lan(cfg: dict):
    path = cfg.get("lan_devices") or ""
    if not path or not os.path.isfile(path):
        return {"available": False, "devices": []}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"available": False, "devices": []}
    devices = []
    for item in data.get("devices", []):
        devices.append({
            "ip": item.get("ip") or "",
            "label": item.get("label") or item.get("hostname") or item.get("kindLabel") or "",
            "kind": item.get("kindLabel") or item.get("kind") or "",
            "vendor": item.get("vendor") or "",
            "online": bool(item.get("online")),
            "latency": (item.get("latency") or {}).get("last"),
            "web_url": item.get("webUrl") or "",
        })
    devices.sort(key=lambda d: (not d["online"], _ip_key(d["ip"])))
    return {
        "available": True,
        "updated_at": data.get("updatedAt"),
        "subnet": data.get("subnet"),
        "total": len(devices),
        "online": sum(1 for d in devices if d["online"]),
        "devices": devices,
    }


def build_overview(index_stats: dict, index_online: bool):
    cfg = load_config()
    return {
        "time": now_iso(),
        "models": load_models(cfg),
        "index": index_stats,
        "index_online": index_online,
        "disks": disk_info(cfg),
        "sessions": load_sessions(cfg),
        "bookmarks": cfg.get("bookmarks", []),
        "lan": load_lan(cfg),
    }
