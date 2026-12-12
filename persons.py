"""人物关系索引：人物 + 关系（有向边），本地 JSON 存储。

数据结构：
    {"generated_at": "...", "persons": [{"id","name","aliases","tags","note","created_at"}],
     "relations": [{"id","from","to","type","note","created_at"}]}

只做本地读写与查询；HTTP 路由在 serve-index.py，页面在 web/persons.html。
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def empty() -> dict:
    return {"generated_at": now(), "persons": [], "relations": []}


def new_id(prefix: str) -> str:
    return prefix + "-" + uuid.uuid4().hex[:8]


def load(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = empty()
    if not isinstance(data, dict):
        data = empty()
    data.setdefault("persons", [])
    data.setdefault("relations", [])
    data.setdefault("generated_at", now())
    return data


def save(path: str, data: dict) -> None:
    data["generated_at"] = now()
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _haystack(person: dict) -> str:
    parts = [person.get("name") or "", person.get("note") or ""]
    parts += [str(x) for x in (person.get("aliases") or [])]
    parts += [str(x) for x in (person.get("tags") or [])]
    return " ".join(parts).lower()


def search(data: dict, query: str = "") -> list:
    query = (query or "").strip().lower()
    if not query:
        return list(data.get("persons") or [])
    return [p for p in (data.get("persons") or []) if query in _haystack(p)]


def relations_of(data: dict, person_id: str) -> list:
    return [r for r in (data.get("relations") or []) if r.get("from") == person_id or r.get("to") == person_id]


def graph(data: dict) -> dict:
    nodes = []
    for person in data.get("persons") or []:
        nodes.append({
            "id": person.get("id"),
            "name": person.get("name") or "",
            "tags": person.get("tags") or [],
        })
    edges = []
    for rel in data.get("relations") or []:
        edges.append({
            "id": rel.get("id"),
            "from": rel.get("from"),
            "to": rel.get("to"),
            "type": rel.get("type") or "",
        })
    return {"nodes": nodes, "edges": edges}
