#!/usr/bin/env python3
"""知识索引本地服务：查询生成索引 + 手工条目增删改 + 隐藏生成条目。

只读采集物 index.json / INDEX.knowledge.md 不被修改；手工数据存 manual.json。
默认只监听 127.0.0.1:8787（无鉴权，不要直接暴露到公网）。

用法：
  python serve-index.py [--host 127.0.0.1] [--port 8787] [--index ...] [--manual ...]

API：
  GET    /api/health
  GET    /api/stats
  GET    /api/search?q=&source=&limit=&include_hidden=1
  GET    /api/entries?source=&offset=&limit=&include_hidden=1
  GET    /api/manual
  POST   /api/manual                 {title,locator,summary?,tags?,url?}
  PATCH  /api/manual/<id>            {title?,locator?,summary?,tags?,url?}
  DELETE /api/manual/<id>
  GET    /api/hidden
  POST   /api/hidden                 {id}
  DELETE /api/hidden                 {id}
  GET    /                           简单搜索/管理页面
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import search_engine  # noqa: E402
import dashboard  # noqa: E402
import persons  # noqa: E402

DEFAULT_INDEX = os.path.join(ROOT, "index.json")
DEFAULT_MANUAL = os.path.join(ROOT, "manual.json")
DEFAULT_PERSONS = os.path.join(ROOT, "persons.json")
CST = timezone(timedelta(hours=8))
MAX_BODY = 1 << 20
COMFY_PORTS = {
    "8188": "http://127.0.0.1:8188",
    "8190": "http://127.0.0.1:8190",
}
COMFY_BASE = os.environ.get("COMFY_BASE", COMFY_PORTS["8188"])
_lock = threading.Lock()
_index_cache = {"mtime": None, "data": None}
_manual_cache = {"mtime": None, "data": None}


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def read_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return fallback


def write_json_atomic(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_index(index_path):
    mtime = os.stat(index_path).st_mtime
    if _index_cache["mtime"] != mtime or _index_cache["data"] is None:
        _index_cache["data"] = read_json(index_path, {})
        _index_cache["mtime"] = mtime
    return _index_cache["data"]


def load_manual(manual_path):
    try:
        mtime = os.stat(manual_path).st_mtime
    except FileNotFoundError:
        mtime = None
    if _manual_cache["mtime"] != mtime or _manual_cache["data"] is None:
        data = read_json(manual_path, {"schema": 1, "entries": [], "hidden": []})
        data.setdefault("entries", [])
        data.setdefault("hidden", [])
        _manual_cache["data"] = data
        _manual_cache["mtime"] = mtime
    return _manual_cache["data"]


def save_manual(manual_path, data):
    with _lock:
        write_json_atomic(manual_path, data)


def clean_tags(tags):
    if isinstance(tags, str):
        tags = [x.strip() for x in re.split(r"[,，]", tags)]
    if not isinstance(tags, list):
        return []
    return [str(x).strip() for x in tags if str(x).strip()][:30]


def manual_entry(body):
    title = str(body.get("title", "")).strip()
    locator = str(body.get("locator", "")).strip()
    if not title:
        raise ValueError("title 不能为空")
    if not locator:
        raise ValueError("locator 不能为空")
    digest = hashlib.sha1(f"{title}\n{locator}\n{datetime.now().timestamp()}".encode()).hexdigest()[:12]
    stamp = now_iso()
    return {
        "id": f"manual:{digest}",
        "source": "manual",
        "kind": "manual",
        "title": title[:300],
        "summary": str(body.get("summary", ""))[:2000],
        "locator": locator[:1000],
        "url": str(body.get("url", "")).strip() or None,
        "tags": clean_tags(body.get("tags")),
        "updated_at": stamp,
        "size": None,
        "first_seen": stamp,
        "last_seen": stamp,
        "extra": {"manual": True},
    }


def merged_entries(index, manual, include_hidden=False):
    hidden = set(manual.get("hidden", []))
    entries = []
    for e in index.get("entries", []):
        if not include_hidden and e.get("id") in hidden:
            continue
        e = dict(e)
        e["hidden"] = e.get("id") in hidden
        entries.append(e)
    for e in manual.get("entries", []):
        e = dict(e)
        e["hidden"] = False
        entries.append(e)
    return entries


_SEARCH_CACHE = {"key": None, "index": None}


def _index_for(entries):
    """条目内容变化时重建内存索引，否则复用。"""
    signature = tuple(
        (e.get("id"), e.get("source"), e.get("title"), e.get("summary"), tuple(e.get("tags") or []))
        for e in entries
    )
    if _SEARCH_CACHE["key"] != signature:
        old = _SEARCH_CACHE.get("index")
        if old is not None:
            old.close()
        _SEARCH_CACHE["index"] = search_engine.SearchIndex(entries)
        _SEARCH_CACHE["key"] = signature
    return _SEARCH_CACHE["index"]


def search(entries, query, source=None, limit=50):
    """分词 + FTS5 检索，按 BM25 降序。"""
    return _index_for(entries).search(query, source, limit)


def search_total(entries, query, source=None):
    return _index_for(entries).total(query, source)


def skills_summary(index):
    domains = {}
    total = 0
    for entry in index.get("entries", []):
        if entry.get("source") != "skills":
            continue
        total += 1
        domain = (entry.get("extra") or {}).get("domain") or "未分类"
        domains[domain] = domains.get(domain, 0) + 1
    ordered = sorted(domains.items(), key=lambda kv: (-kv[1], kv[0]))
    return {"total": total, "domains": [{"name": k, "count": v} for k, v in ordered]}


def repos_summary(index):
    out = []
    for entry in index.get("entries", []):
        if entry.get("source") != "repos":
            continue
        extra = entry.get("extra") or {}
        out.append({
            "title": entry.get("title"),
            "url": entry.get("url"),
            "locator": entry.get("locator"),
            "last_commit": extra.get("last_commit"),
            "updated_at": entry.get("updated_at"),
        })
    return {"repos": out}


def categories_summary(index, manual):
    entries = list(index.get("entries", [])) + list(manual.get("entries", []))
    sources, kinds, domains, tags = {}, {}, {}, {}
    for entry in entries:
        src = entry.get("source") or "?"
        sources[src] = sources.get(src, 0) + 1
        kind = entry.get("kind") or "?"
        kinds[kind] = kinds.get(kind, 0) + 1
        if src == "skills":
            domain = (entry.get("extra") or {}).get("domain") or "未分类"
            domains[domain] = domains.get(domain, 0) + 1
        for tag in entry.get("tags") or []:
            tags[tag] = tags.get(tag, 0) + 1

    def top(counter, limit=30):
        return [{"name": k, "count": v} for k, v in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]

    return {"sources": top(sources), "kinds": top(kinds), "domains": top(domains), "tags": top(tags, 24)}


def stats(index, entries_all, manual):
    counts = {}
    for e in entries_all:
        counts[e.get("source", "?")] = counts.get(e.get("source", "?"), 0) + 1
    return {
        "generated_at": index.get("generated_at"),
        "total": len(entries_all),
        "hidden": len(manual.get("hidden", [])),
        "manual": len(manual.get("entries", [])),
        "sources": counts,
        "index_entries": len(index.get("entries", [])),
    }


STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def serve_static(web_dir, rel_path):
    """把 URL 路径映射到 web_dir 内的静态文件；越界或未知类型返回 None。"""
    rel = (rel_path or "").lstrip("/") or "index.html"
    root = os.path.normpath(web_dir)
    full = os.path.normpath(os.path.join(root, rel))
    if full != root and not full.startswith(root + os.sep):
        return None
    if not os.path.isfile(full):
        return None
    ctype = STATIC_TYPES.get(os.path.splitext(full)[1].lower())
    if not ctype:
        return None
    with open(full, "rb") as fh:
        return ctype, fh.read()


class Handler(BaseHTTPRequestHandler):
    server_version = "KnowledgeIndex/1.0"

    def log_message(self, fmt, *args):
        # 静默运行：日志写文件由启动方重定向；这里只保留错误。
        if args and str(args[0]).startswith(("4", "5")):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _json_body(self):
        try:
            n = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            n = 0
        if n > MAX_BODY:
            raise ValueError("body too large")
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("body 必须是 JSON 对象")
        return data

    def _paths(self):
        index_path = self.server.index_path
        manual_path = self.server.manual_path
        index = load_index(index_path)
        manual = load_manual(manual_path)
        return index, manual

    def _comfy(self, method, target, payload=None, timeout=90, base=None):
        url = (base or COMFY_BASE) + target
        req = urllib.request.Request(url, data=payload, method=method)
        if payload is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read(), resp.headers.get("Content-Type", "application/json")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), "application/json"

    def _comfy_models(self, target="/object_info/CheckpointLoaderSimple", base=None):
        status, raw, _ = self._comfy("GET", target, base=base)
        if status != 200:
            return status, {"error": "comfy unreachable", "status": status}
        try:
            data = json.loads(raw.decode("utf-8"))
            names = data["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            return 200, {"checkpoints": []}
        return 200, {"ok": True, "base": base or COMFY_BASE, "checkpoints": list(names)}

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                served = serve_static(self.server.web_dir, "index.html")
                if served is None:
                    return self._send(500, {"error": "web/index.html 不存在；用 --web-dir 指定前端目录"})
                return self._send(200, served[1], served[0])
            if path.startswith("/assets/"):
                served = serve_static(self.server.web_dir, path.lstrip("/"))
                if served is None:
                    return self._send(404, {"error": "not found"})
                return self._send(200, served[1], served[0])
            if path.startswith("/canvas-app/"):
                served = serve_static(self.server.web_dir, path.lstrip("/"))
                if served is None:
                    return self._send(404, {"error": "not found"})
                return self._send(200, served[1], served[0])
            if path.endswith(".html") and path != "/":
                served = serve_static(self.server.web_dir, path.lstrip("/"))
                if served is None:
                    return self._send(404, {"error": "not found"})
                return self._send(200, served[1], served[0])
            if path == "/api/health":
                index, manual = self._paths()
                return self._send(200, {"ok": True, "generated_at": index.get("generated_at"),
                                        "entries": len(index.get("entries", [])),
                                        "manual": len(manual.get("entries", []))})
            if path == "/api/stats":
                index, manual = self._paths()
                every = merged_entries(index, manual, include_hidden=True)
                return self._send(200, stats(index, every, manual))
            if path == "/api/overview":
                index, manual = self._paths()
                every = merged_entries(index, manual, include_hidden=True)
                return self._send(200, dashboard.build_overview(stats(index, every, manual), True))
            if path == "/api/skills":
                index, _ = self._paths()
                return self._send(200, skills_summary(index))
            if path == "/api/repos":
                index, _ = self._paths()
                return self._send(200, repos_summary(index))
            if path == "/api/categories":
                index, manual = self._paths()
                return self._send(200, categories_summary(index, manual))
            if path == "/api/persons":
                data = persons.load(self.server.persons_path)
                q = (query.get("q") or [""])[0]
                found = persons.search(data, q)
                return self._send(200, {
                    "generated_at": data.get("generated_at"),
                    "persons": found,
                    "relations": data.get("relations", []),
                })
            if path == "/api/persons/graph":
                return self._send(200, persons.graph(persons.load(self.server.persons_path)))
            if path == "/api/comfy/models":
                code, data = self._comfy_models()
                return self._send(code, data)
            comfy_match = re.match(r"^/api/comfy/(\d{4})(/.*)$", path)
            if comfy_match:
                port, sub = comfy_match.group(1), comfy_match.group(2)
                base = COMFY_PORTS.get(port)
                if not base:
                    return self._send(400, {"error": "未知的 ComfyUI 端口：" + port})
                if sub == "/models":
                    code, data = self._comfy_models(base=base)
                    return self._send(code, data)
                if sub == "/view":
                    status, raw, ctype = self._comfy("GET", "/view?" + parsed.query, base=base)
                    return self._send(status, raw, ctype)
                if sub.startswith("/history/"):
                    status, raw, ctype = self._comfy("GET", sub, base=base)
                    return self._send(status, raw, ctype)
                return self._send(404, {"error": "not found"})
            if path == "/api/comfy/view":
                status, raw, ctype = self._comfy("GET", "/view?" + parsed.query)
                return self._send(status, raw, ctype)
            if path.startswith("/api/comfy/history/"):
                status, raw, ctype = self._comfy("GET", "/history/" + path.rsplit("/", 1)[-1])
                return self._send(status, raw, ctype)
            if path == "/api/search":
                index, manual = self._paths()
                include = query.get("include_hidden", ["0"])[0] in ("1", "true", "yes")
                every = merged_entries(index, manual, include_hidden=include)
                source = query.get("source", ["all"])[0]
                q = query.get("q", [""])[0]
                limit = int(query.get("limit", ["50"])[0] or 50)
                picked = search(every, q, source, limit)
                return self._send(200, {"query": q, "source": source, "total": search_total(every, q, source), "entries": picked})
            if path == "/api/entries":
                index, manual = self._paths()
                include = query.get("include_hidden", ["0"])[0] in ("1", "true", "yes")
                every = merged_entries(index, manual, include_hidden=include)
                source = query.get("source", ["all"])[0]
                if source != "all":
                    every = [e for e in every if e.get("source") == source]
                every.sort(key=lambda e: (str(e.get("source", "")), str(e.get("title", ""))))
                offset = max(0, int(query.get("offset", ["0"])[0] or 0))
                limit = max(1, min(500, int(query.get("limit", ["100"])[0] or 100)))
                return self._send(200, {"total": len(every), "offset": offset, "entries": every[offset:offset + limit]})
            if path == "/api/manual":
                _, manual = self._paths()
                return self._send(200, {"entries": manual.get("entries", [])})
            if path == "/api/hidden":
                _, manual = self._paths()
                return self._send(200, {"hidden": manual.get("hidden", [])})
            return self._send(404, {"error": "not found"})
        except Exception as exc:  # noqa: BLE001
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})

    def do_POST(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/api/upload/image":
            ctype = self.headers.get("Content-Type", "")
            try:
                size = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                size = 0
            raw = self.rfile.read(size) if size else b""
            req = urllib.request.Request(COMFY_BASE + "/upload/image", data=raw, method="POST")
            req.add_header("Content-Type", ctype)
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    return self._send(resp.status, resp.read(), "application/json; charset=utf-8")
            except urllib.error.HTTPError as exc:
                return self._send(exc.code, exc.read(), "application/json; charset=utf-8")
        try:
            body = self._json_body()
            if path == "/api/persons":
                name = str(body.get("name", "")).strip()
                if not name:
                    raise ValueError("name 不能为空")
                data = persons.load(self.server.persons_path)
                person = {
                    "id": persons.new_id("p"),
                    "name": name[:80],
                    "aliases": clean_tags(body.get("aliases")),
                    "tags": clean_tags(body.get("tags")),
                    "note": str(body.get("note", ""))[:2000],
                    "created_at": now_iso(),
                }
                data["persons"].append(person)
                persons.save(self.server.persons_path, data)
                return self._send(201, person)
            if path == "/api/relations":
                from_id = str(body.get("from", "")).strip()
                to_id = str(body.get("to", "")).strip()
                rel_type = str(body.get("type", "")).strip()
                if not from_id or not to_id or not rel_type:
                    raise ValueError("from / to / type 不能为空")
                if from_id == to_id:
                    raise ValueError("不能和自己建立关系")
                data = persons.load(self.server.persons_path)
                ids = {p.get("id") for p in data.get("persons", [])}
                if from_id not in ids or to_id not in ids:
                    raise ValueError("人物不存在")
                rel = {
                    "id": persons.new_id("r"),
                    "from": from_id,
                    "to": to_id,
                    "type": rel_type[:40],
                    "note": str(body.get("note", ""))[:1000],
                    "created_at": now_iso(),
                }
                data["relations"].append(rel)
                persons.save(self.server.persons_path, data)
                return self._send(201, rel)
            index, manual = self._paths()
            if path == "/api/manual":
                entry = manual_entry(body)
                manual["entries"].append(entry)
                save_manual(self.server.manual_path, manual)
                return self._send(201, entry)
            if path == "/api/hidden":
                ident = str(body.get("id", "")).strip()
                if not ident:
                    raise ValueError("id 不能为空")
                ids = {e.get("id") for e in index.get("entries", [])}
                if ident not in ids:
                    raise ValueError("只能隐藏生成索引里的条目")
                hidden = manual.setdefault("hidden", [])
                if ident not in hidden:
                    hidden.append(ident)
                save_manual(self.server.manual_path, manual)
                return self._send(200, {"hidden": hidden})
            if path == "/api/comfy/prompt":
                status, raw, _ = self._comfy("POST", "/prompt", json.dumps(body).encode("utf-8"))
                return self._send(status, raw, "application/json; charset=utf-8")
            comfy_prompt = re.match(r"^/api/comfy/(\d{4})/prompt$", path)
            if comfy_prompt:
                base = COMFY_PORTS.get(comfy_prompt.group(1))
                if not base:
                    return self._send(400, {"error": "未知的 ComfyUI 端口：" + comfy_prompt.group(1)})
                status, raw, _ = self._comfy("POST", "/prompt", json.dumps(body).encode("utf-8"), base=base)
                return self._send(status, raw, "application/json; charset=utf-8")
            return self._send(404, {"error": "not found"})
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})

    def do_PATCH(self):
        path = unquote(urlsplit(self.path).path)
        try:
            pm = re.fullmatch(r"/api/persons/(.+)", path)
            if pm:
                ident = pm.group(1)
                body = self._json_body()
                data = persons.load(self.server.persons_path)
                person = next((p for p in data["persons"] if p.get("id") == ident), None)
                if not person:
                    return self._send(404, {"error": "没有这个人物"})
                if "name" in body:
                    name = str(body["name"]).strip()
                    if not name:
                        raise ValueError("name 不能为空")
                    person["name"] = name[:80]
                if "aliases" in body:
                    person["aliases"] = clean_tags(body["aliases"])
                if "tags" in body:
                    person["tags"] = clean_tags(body["tags"])
                if "note" in body:
                    person["note"] = str(body["note"])[:2000]
                person["updated_at"] = now_iso()
                persons.save(self.server.persons_path, data)
                return self._send(200, person)
            rm = re.fullmatch(r"/api/relations/(.+)", path)
            if rm:
                ident = rm.group(1)
                body = self._json_body()
                data = persons.load(self.server.persons_path)
                rel = next((r for r in data["relations"] if r.get("id") == ident), None)
                if not rel:
                    return self._send(404, {"error": "没有这个关系"})
                if "type" in body:
                    rel_type = str(body["type"]).strip()
                    if not rel_type:
                        raise ValueError("type 不能为空")
                    rel["type"] = rel_type[:40]
                if "note" in body:
                    rel["note"] = str(body["note"])[:1000]
                rel["updated_at"] = now_iso()
                persons.save(self.server.persons_path, data)
                return self._send(200, rel)
            m = re.fullmatch(r"/api/manual/(.+)", path)
            if not m:
                return self._send(404, {"error": "not found"})
            ident = m.group(1)
            body = self._json_body()
            _, manual = self._paths()
            entry = next((e for e in manual.get("entries", []) if e.get("id") == ident), None)
            if not entry:
                return self._send(404, {"error": "没有这个手工条目"})
            if "title" in body:
                title = str(body["title"]).strip()
                if not title:
                    raise ValueError("title 不能为空")
                entry["title"] = title[:300]
            if "locator" in body:
                locator = str(body["locator"]).strip()
                if not locator:
                    raise ValueError("locator 不能为空")
                entry["locator"] = locator[:1000]
            if "summary" in body:
                entry["summary"] = str(body["summary"])[:2000]
            if "url" in body:
                entry["url"] = str(body["url"]).strip() or None
            if "tags" in body:
                entry["tags"] = clean_tags(body["tags"])
            entry["updated_at"] = now_iso()
            entry["last_seen"] = entry["updated_at"]
            save_manual(self.server.manual_path, manual)
            return self._send(200, entry)
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})

    def do_DELETE(self):
        path = unquote(urlsplit(self.path).path)
        try:
            pm = re.fullmatch(r"/api/persons/(.+)", path)
            if pm:
                ident = pm.group(1)
                data = persons.load(self.server.persons_path)
                before = len(data["persons"])
                data["persons"] = [p for p in data["persons"] if p.get("id") != ident]
                if len(data["persons"]) == before:
                    return self._send(404, {"error": "没有这个人物"})
                data["relations"] = [r for r in data["relations"] if r.get("from") != ident and r.get("to") != ident]
                persons.save(self.server.persons_path, data)
                return self._send(200, {"deleted": ident})
            rm = re.fullmatch(r"/api/relations/(.+)", path)
            if rm:
                ident = rm.group(1)
                data = persons.load(self.server.persons_path)
                before = len(data["relations"])
                data["relations"] = [r for r in data["relations"] if r.get("id") != ident]
                if len(data["relations"]) == before:
                    return self._send(404, {"error": "没有这个关系"})
                persons.save(self.server.persons_path, data)
                return self._send(200, {"deleted": ident})
            m = re.fullmatch(r"/api/manual/(.+)", path)
            if m:
                ident = m.group(1)
                _, manual = self._paths()
                before = len(manual.get("entries", []))
                manual["entries"] = [e for e in manual.get("entries", []) if e.get("id") != ident]
                if len(manual["entries"]) == before:
                    return self._send(404, {"error": "没有这个手工条目"})
                save_manual(self.server.manual_path, manual)
                return self._send(200, {"deleted": ident})
            if path == "/api/hidden":
                body = self._json_body()
                ident = str(body.get("id", "")).strip()
                _, manual = self._paths()
                manual["hidden"] = [x for x in manual.get("hidden", []) if x != ident]
                save_manual(self.server.manual_path, manual)
                return self._send(200, {"hidden": manual.get("hidden", [])})
            return self._send(404, {"error": "not found"})
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})


def main() -> int:
    parser = argparse.ArgumentParser(description="知识索引本地查询/手工条目服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--index", default=DEFAULT_INDEX)
    parser.add_argument("--manual", default=DEFAULT_MANUAL)
    parser.add_argument("--persons", default=DEFAULT_PERSONS,
                        help="人物关系索引 JSON（人物 + 关系）")
    parser.add_argument("--web-dir", default=os.path.join(ROOT, "web"),
                        help="前端静态目录（与索引/API 分离，可单独替换）")
    args = parser.parse_args()
    if not os.path.exists(args.index):
        print(f"index 不存在：{args.index}", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.index_path = args.index
    server.manual_path = args.manual
    server.persons_path = args.persons
    server.web_dir = args.web_dir
    print(f"knowledge index service: http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
