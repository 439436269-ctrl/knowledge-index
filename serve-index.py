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
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import search_engine  # noqa: E402

DEFAULT_INDEX = os.path.join(ROOT, "index.json")
DEFAULT_MANUAL = os.path.join(ROOT, "manual.json")
CST = timezone(timedelta(hours=8))
MAX_BODY = 1 << 20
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


def html_page():
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>知识索引服务</title>
<style>
:root{--bg:#0b1018;--panel:#121a27;--line:#223044;--text:#e6edf7;--muted:#9aa7ba;--accent:#4c9aff;--warn:#f5a524;--green:#34d399}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.6 system-ui,"Segoe UI",sans-serif}
header{padding:22px 26px 10px;border-bottom:1px solid var(--line)}h1{margin:0;font-size:19px}
.sub{color:var(--muted);font-size:12px;margin-top:4px}
main{max-width:1100px;margin:0 auto;padding:18px 22px 60px}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:16px 0}
input,select,textarea{background:#0d1522;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:inherit}
input,select{height:38px}textarea{width:100%;min-height:64px;resize:vertical}
button{background:var(--accent);color:#06101f;border:0;border-radius:8px;padding:8px 13px;font:inherit;cursor:pointer;font-weight:600}
button.ghost{background:transparent;color:var(--text);border:1px solid var(--line);font-weight:500}
button.danger{background:#3a1b23;color:#ffb4c0;border:1px solid #6b2a39}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;margin:10px 0}
.row{display:flex;gap:12px;align-items:flex-start}.row .body{flex:1;min-width:0}
.tag{display:inline-block;font-size:11px;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:1px 8px;margin-right:6px}
.title{font-weight:650}.loc{font:12px/1.5 ui-monospace,Consolas,monospace;color:var(--muted);word-break:break-all}
.summary{color:#c7d2e2;font-size:13px;margin-top:4px;max-height:66px;overflow:hidden}
.actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.actions button{padding:5px 9px;font-size:12px}
.hidden{opacity:.55}
#status{color:var(--muted);font-size:12px;min-height:18px}
dialog{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:14px;width:min(620px,94vw)}
dialog::backdrop{background:rgba(0,0,0,.55)}label{display:block;font-size:12px;color:var(--muted);margin:10px 0 4px}
</style></head><body>
<header><h1>知识索引服务 <span class="tag">local</span></h1>
<div class="sub">生成索引只读；手工条目与隐藏项存 manual.json。<span id="meta"></span></div></header>
<main>
<div class="bar">
<input id="q" placeholder="搜标题 / 摘要 / 路径 / 标签" style="flex:1;min-width:220px">
<select id="source"><option value="all">全部来源</option></select>
<label style="margin:0;color:var(--text)"><input type="checkbox" id="showHidden"> 含已隐藏</label>
<button class="ghost" id="refresh">刷新</button>
<button id="addBtn">新增手工条目</button>
</div>
<div id="status"></div>
<div id="list"></div>
</main>
<dialog id="dlg"><form id="form" method="dialog">
<h3 id="dlgTitle" style="margin:0 0 8px">新增手工条目</h3>
<label>标题 *</label><input id="fTitle" required style="width:100%">
<label>位置 / 路径 *</label><input id="fLocator" required style="width:100%" placeholder="URL、文件路径或 NAS 路径">
<label>摘要</label><textarea id="fSummary"></textarea>
<label>标签（逗号分隔）</label><input id="fTags" style="width:100%">
<label>URL（可选）</label><input id="fUrl" style="width:100%">
<div class="actions" style="justify-content:flex-end;margin-top:14px">
<button type="button" class="ghost" id="cancel">取消</button><button type="submit" id="save">保存</button>
</div></form></dialog>
<script>
const $ = (s) => document.querySelector(s);
let editing = null;
const esc = (s) => String(s ?? '');
function el(tag, cls, text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n}
async function api(path, opts){const r=await fetch(path, opts); if(!r.ok){let m='HTTP '+r.status;try{m=(await r.json()).error||m}catch{};throw new Error(m)} return r.status===204?null:r.json()}
async function loadMeta(){const s=await api('/api/stats'); const sel=$('#source'); const cur=sel.value;
 while(sel.options.length>1)sel.remove(1);
 for(const k of Object.keys(s.sources).sort()){const o=document.createElement('option');o.value=k;o.textContent=k+' ('+s.sources[k]+')';sel.appendChild(o)}
 sel.value=cur||'all'; $('#meta').textContent=' 共 '+s.total+' 条，手工 '+s.manual+' 条，隐藏 '+s.hidden+' 条，索引生成 '+s.generated_at;}
async function load(){const q=$('#q').value.trim(); const src=$('#source').value; const inc=$('#showHidden').checked?'&include_hidden=1':'';
 $('#status').textContent='查询中…'; try{const r=await api('/api/search?q='+encodeURIComponent(q)+'&source='+encodeURIComponent(src)+'&limit=200'+inc);
 const list=$('#list'); list.textContent=''; $('#status').textContent=r.total+' 条结果';
 for(const e of r.entries) list.appendChild(card(e));}catch(err){$('#status').textContent='错误：'+err.message}}
function card(e){const box=el('div','card'+(e.hidden?' hidden':''));
 const row=el('div','row');
 const body=el('div','body');
 const tags=el('div'); tags.appendChild(el('span','tag',e.source||'?')); if(e.kind)tags.appendChild(el('span','tag',e.kind)); if(e.hidden)tags.appendChild(el('span','tag','已隐藏')); body.appendChild(tags);
 body.appendChild(el('div','title',e.title||'(无标题)'));
 if(e.summary)body.appendChild(el('div','summary',e.summary));
 body.appendChild(el('div','loc',e.locator||''));
 row.appendChild(body); box.appendChild(row);
 const acts=el('div','actions');
 if(e.url){const a=el('a','','打开链接'); a.href=e.url; a.target='_blank'; a.rel='noreferrer'; a.style.color='var(--accent)'; acts.appendChild(a)}
 if(e.source==='manual'){const ed=el('button','ghost','编辑');ed.onclick=()=>openEdit(e);acts.appendChild(ed);
  const del=el('button','danger','删除');del.onclick=()=>removeManual(e);acts.appendChild(del)}
 else {const hb=el('button','ghost',e.hidden?'恢复':'隐藏');hb.onclick=()=>toggleHidden(e);acts.appendChild(hb)}
 box.appendChild(acts); return box}
function openAdd(){editing=null;$('#dlgTitle').textContent='新增手工条目';$('#fTitle').value='';$('#fLocator').value='';$('#fSummary').value='';$('#fTags').value='';$('#fUrl').value='';$('#dlg').showModal()}
function openEdit(e){editing=e;$('#dlgTitle').textContent='编辑手工条目';$('#fTitle').value=e.title||'';$('#fLocator').value=e.locator||'';$('#fSummary').value=e.summary||'';$('#fTags').value=(e.tags||[]).join(', ');$('#fUrl').value=e.url||'';$('#dlg').showModal()}
$('#form').addEventListener('submit',async(ev)=>{ev.preventDefault();const body={title:$('#fTitle').value,locator:$('#fLocator').value,summary:$('#fSummary').value,tags:$('#fTags').value,url:$('#fUrl').value};
 try{if(editing)await api('/api/manual/'+encodeURIComponent(editing.id),{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 else await api('/api/manual',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 $('#dlg').close();await loadMeta();load()}catch(err){alert(err.message)}})
$('#cancel').onclick=()=>$('#dlg').close();
async function removeManual(e){if(!confirm('删除「'+e.title+'」？'))return;try{await api('/api/manual/'+encodeURIComponent(e.id),{method:'DELETE'});await loadMeta();load()}catch(err){alert(err.message)}}
async function toggleHidden(e){try{await api('/api/hidden',{method:e.hidden?'DELETE':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:e.id})});await loadMeta();load()}catch(err){alert(err.message)}}
$('#addBtn').onclick=openAdd; $('#refresh').onclick=()=>{loadMeta();load()};
let timer=null;$('#q').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(load,180)});
$('#source').addEventListener('change',load);$('#showHidden').addEventListener('change',load);
loadMeta();load();
</script></body></html>"""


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

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                return self._send(200, html_page(), "text/html; charset=utf-8")
            if path == "/api/health":
                index, manual = self._paths()
                return self._send(200, {"ok": True, "generated_at": index.get("generated_at"),
                                        "entries": len(index.get("entries", [])),
                                        "manual": len(manual.get("entries", []))})
            if path == "/api/stats":
                index, manual = self._paths()
                every = merged_entries(index, manual, include_hidden=True)
                return self._send(200, stats(index, every, manual))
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
        try:
            body = self._json_body()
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
            return self._send(404, {"error": "not found"})
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            return self._send(500, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})

    def do_PATCH(self):
        path = unquote(urlsplit(self.path).path)
        m = re.fullmatch(r"/api/manual/(.+)", path)
        try:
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
    args = parser.parse_args()
    if not os.path.exists(args.index):
        print(f"index 不存在：{args.index}", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.index_path = args.index
    server.manual_path = args.manual
    print(f"knowledge index service: http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
