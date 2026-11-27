"""Knowledge index across five locations: skills, repos, Feishu, ZSpace, local files.

The tool only reads metadata, never document bodies or credential values. It
writes a machine-readable ``index.json`` and a human-readable ``INDEX.md``.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from adapters import feishu, local, repos, skills, zspace  # noqa: E402
from adapters.base import SOURCE_LABELS, SOURCE_ORDER, even_sample, iso_now  # noqa: E402
from search_engine import SearchIndex  # noqa: E402

TOOL = "ki.py"
SCHEMA = 1

DEFAULT_CONFIG = {
    "schema": SCHEMA,
    "sources": {
        "skills": {
            "enabled": True,
            "root": "~/.agents/skills",
            "registry_dir": "~/.local/share/knowledge-index",
        },
        "repos": {
            "enabled": True,
            "roots": ["~/code", "~/work/repos"],
            "max_depth": 1,
        },
        "feishu": {
            "enabled": True,
            "lark_cli": "lark-cli",
            "lark_config_dir": "~/.lark-cli-main",
            "spaces": [],
            "node_depth": 2,
            "max_nodes_per_space": 200,
            "bitable_tokens": [],
            "delay_s": 0.12,
        },
        "zspace": {
            "enabled": True,
            "python": "python",
            "root": "/public",
            "depth": 2,
            "max_entries": 500,
        },
        "local": {
            "enabled": True,
            "roots": [
                {"path": "~/docs", "depth": 2, "label": "工作文档"},
                {"path": "$DSH_HOME", "depth": 1, "label": "规则与配置"},
            ],
            "include_ext": [".md", ".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".html"],
            "max_size_mb": 8,
            "max_entries": 5000,
        },
    },
}

ADAPTERS = {
    "skills": skills.collect,
    "repos": repos.collect,
    "feishu": feishu.collect,
    "zspace": zspace.collect,
    "local": local.collect,
}


def deep_merge(base: dict, override: dict) -> dict:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(path: str | None) -> dict:
    config = copy.deepcopy(DEFAULT_CONFIG)
    if path:
        with open(path, encoding="utf-8-sig") as handle:
            deep_merge(config, json.load(handle))
    if config.get("schema") != SCHEMA:
        raise SystemExit(f"unsupported config schema: {config.get('schema')}")
    return config


def parse_sources(value: str | None) -> list[str] | None:
    """Parse ``--sources skills,repos`` into the canonical source order.

    ``None`` means "all sources". An unknown name is an error rather than a
    silently ignored one, because a typo here would otherwise leave a source
    out of the refresh without anyone noticing.
    """
    if not value:
        return None
    names = [item.strip() for item in value.split(",") if item.strip()]
    if not names:
        raise SystemExit(f"no sources given; choose from {', '.join(SOURCE_ORDER)}")
    unknown = [name for name in names if name not in SOURCE_ORDER]
    if unknown:
        raise SystemExit(
            f"unknown source(s): {', '.join(unknown)}; choose from {', '.join(SOURCE_ORDER)}"
        )
    return [source for source in SOURCE_ORDER if source in names]


def collect_entries(
    config: dict, limit: int, selected: list[str] | None = None
) -> tuple[list[dict], dict]:
    active = list(selected) if selected is not None else list(SOURCE_ORDER)
    all_entries: list[dict] = []
    stats: dict = {}
    for source in active:
        settings = config["sources"].get(source, {})
        if not settings.get("enabled", True):
            stats[source] = {
                "enabled": False,
                "available": 0,
                "collected": 0,
                "errors": [],
                "elapsed_s": 0.0,
            }
            continue
        started = time.time()
        try:
            found, errors, meta = ADAPTERS[source](settings)
        except Exception:  # noqa: BLE001 - one source must not kill the index
            found = []
            errors = [traceback.format_exc(limit=3).strip()]
            meta = {}
        elapsed = round(time.time() - started, 2)
        available = int(meta.get("available", len(found)))
        stats[source] = {
            "enabled": True,
            "available": available,
            "full_count": len(found),
            "collected": 0,
            "errors": list(errors),
            "elapsed_s": elapsed,
        }
        for key, value in meta.items():
            if key != "available":
                stats[source][key] = value
        all_entries.extend(found)

    if limit > 0:
        chosen: list[dict] = []
        for source in active:
            pool = [entry for entry in all_entries if entry["source"] == source]
            picked = even_sample(pool, limit)
            stats[source]["collected"] = len(picked)
            stats[source]["truncated"] = len(pool) - len(picked)
            chosen.extend(picked)
        all_entries = chosen
    else:
        for source in active:
            stats[source]["collected"] = sum(
                1 for entry in all_entries if entry["source"] == source
            )
            stats[source]["truncated"] = 0

    order = {source: index for index, source in enumerate(SOURCE_ORDER)}
    all_entries.sort(key=lambda entry: (order[entry["source"]], entry["title"].casefold()))
    return all_entries, stats


def load_previous_entries(previous_path: str | None) -> dict[str, list[dict]]:
    """Group the previous index by source, so skipped sources can be carried."""
    grouped: dict[str, list[dict]] = {source: [] for source in SOURCE_ORDER}
    if not previous_path or not os.path.isfile(previous_path):
        return grouped
    try:
        payload = load_index(previous_path)
        for entry in payload.get("entries", []):
            source = entry.get("source")
            if source in grouped:
                grouped[source].append(entry)
    except (OSError, ValueError, KeyError):
        return {source: [] for source in SOURCE_ORDER}
    return grouped


def merge_first_seen(entries: list[dict], previous_path: str | None) -> list[dict]:
    previous: dict[str, dict] = {}
    if previous_path and os.path.isfile(previous_path):
        try:
            with open(previous_path, encoding="utf-8-sig") as handle:
                payload = json.load(handle)
            previous = {entry["id"]: entry for entry in payload.get("entries", [])}
        except (OSError, ValueError, KeyError):
            previous = {}
    now = iso_now()
    for entry in entries:
        old = previous.get(entry["id"], {})
        entry["first_seen"] = old.get("first_seen") or now
        entry["last_seen"] = now
    return entries


def build_index(
    config: dict,
    limit: int,
    previous_path: str | None = None,
    sources: list[str] | None = None,
) -> dict:
    active = list(sources) if sources is not None else list(SOURCE_ORDER)
    entries, stats = collect_entries(config, limit, active)
    # Only refreshed entries get a new last_seen; carried entries are copied
    # as-is so the index never claims to have re-verified a source it skipped.
    merge_first_seen(entries, previous_path)
    previous = load_previous_entries(previous_path)
    skipped = [source for source in SOURCE_ORDER if source not in active]
    for source in skipped:
        carried = previous.get(source, [])
        entries.extend(carried)
        stats[source] = {
            "enabled": True,
            "available": len(carried),
            "full_count": len(carried),
            "collected": len(carried),
            "errors": [],
            "elapsed_s": 0.0,
            "skipped": True,
            "carried": len(carried),
        }
    order = {source: index for index, source in enumerate(SOURCE_ORDER)}
    entries.sort(key=lambda entry: (order[entry["source"]], entry["title"].casefold()))
    return {
        "schema": SCHEMA,
        "tool": TOOL,
        "generated_at": iso_now(),
        "mode": "sample" if limit > 0 else "full",
        "limit_per_source": limit,
        "refreshed_sources": active,
        "skipped_sources": skipped,
        "sources": stats,
        "entries": entries,
    }


def write_json(path: str, payload: dict) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")


def load_index(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def _cell(value: str, limit: int = 100) -> str:
    text = (value or "").replace("|", "／").replace("\n", " ").strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text or "—"


def _locator_cell(entry: dict) -> str:
    url = entry.get("url")
    locator = str(entry.get("locator") or "")
    if entry["source"] == "feishu" and url:
        return f"[打开]({url})"
    cell = "`" + locator.replace("`", "'") + "`"
    if url:
        cell += f" · [远程]({url})"
    return cell


def render_markdown(index: dict) -> str:
    mode = "样本" if index.get("mode") == "sample" else "全量"
    entries = index.get("entries") or []
    lines = [
        f"# 知识索引（{mode}）",
        "",
        f"> 生成于 {index.get('generated_at', '')} · {len(entries)} 条 · "
        f"来源 {len([s for s in index.get('sources', {}) if index['sources'][s].get('enabled')])} 个",
        "> 由 `ki.py` 生成，请勿手改；正文与凭据值不在索引里。",
        "",
        "## 来源覆盖",
        "",
        "| 来源 | 本次条目 | 可用 | 耗时 | 状态 |",
        "|---|---:|---:|---:|---|",
    ]
    for source in SOURCE_ORDER:
        stat = index.get("sources", {}).get(source)
        if not stat:
            continue
        if not stat.get("enabled", True):
            lines.append(f"| {SOURCE_LABELS[source]} | 0 | — | — | 已停用 |")
            continue
        if stat.get("skipped"):
            if stat.get("carried"):
                status = f"沿用上次 {stat['carried']} 条（本次未刷新）"
            else:
                status = "本次未刷新（上次索引里没有）"
        else:
            status = "ok" if not stat.get("errors") else f"{len(stat['errors'])} 条错误"
            if stat.get("truncated"):
                status += f"（抽样自 {stat.get('available', '?')}）"
        lines.append(
            f"| {SOURCE_LABELS[source]} | {stat.get('collected', 0)} | "
            f"{stat.get('available', '?')} | {stat.get('elapsed_s', 0)}s | {status} |"
        )
    skipped = [
        source
        for source in SOURCE_ORDER
        if index.get("sources", {}).get(source, {}).get("skipped")
    ]
    if skipped:
        lines += [
            "",
            "> 增量刷新：只重扫了 "
            + "、".join(SOURCE_LABELS[source] for source in index.get("refreshed_sources", []))
            + "；"
            + "、".join(SOURCE_LABELS[source] for source in skipped)
            + " 沿用上一份索引的条目，`last_seen` 未变（本次没有重新核实，不代表删除）。",
        ]
    lines += ["", "## 条目", ""]
    for source in SOURCE_ORDER:
        subset = [entry for entry in entries if entry["source"] == source]
        if not subset:
            continue
        lines += [f"### {SOURCE_LABELS[source]}（{len(subset)}）", ""]
        lines += ["| 条目 | 一句话 / 摘要 | 位置 |", "|---|---|---|"]
        for entry in subset:
            lines.append(
                f"| {_cell(entry.get('title', ''), 60)} | {_cell(entry.get('summary', ''))} | "
                f"{_locator_cell(entry)} |"
            )
        lines.append("")
    lines += [
        "## 怎么用",
        "",
        "- 查询：`python ki.py search <关键词>`",
        "- 刷新样本：`python ki.py sample --limit 8`",
        "- 全量采集：`python ki.py collect --out index.json`",
        "",
    ]
    return "\n".join(lines)


def cmd_collect(args) -> int:
    config = load_config(args.config)
    sources = parse_sources(args.sources)
    if sources and not (args.previous and os.path.isfile(args.previous)):
        print(
            "warning: --sources without an existing --previous index; "
            "the other sources will be empty in the output"
        )
    index = build_index(config, args.limit, args.previous, sources)
    write_json(args.out, index)
    print(f"wrote {args.out}: {len(index['entries'])} entries ({index['mode']})")
    for source in SOURCE_ORDER:
        stat = index["sources"][source]
        if not stat.get("enabled", True):
            continue
        if stat.get("skipped"):
            print(
                f"  {source:7s} carried={stat.get('carried', 0):3d} "
                f"(not refreshed this run)"
            )
            continue
        print(
            f"  {source:7s} collected={stat['collected']:3d} available={stat['available']:4d} "
            f"errors={len(stat['errors'])}"
        )
    return 0


def cmd_render(args) -> int:
    index = load_index(args.index)
    text = render_markdown(index)
    directory = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(directory, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(f"wrote {args.out}: {len(text)} bytes")
    return 0


def cmd_sample(args) -> int:
    config = load_config(args.config)
    os.makedirs(args.out_dir, exist_ok=True)
    index = build_index(config, args.limit, None)
    write_json(os.path.join(args.out_dir, "index.json"), index)
    with open(os.path.join(args.out_dir, "INDEX.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_markdown(index))
    write_json(os.path.join(args.out_dir, "config.used.json"), config)
    manifest = {
        "schema": SCHEMA,
        "tool": TOOL,
        "generated_at": index["generated_at"],
        "mode": index["mode"],
        "limit_per_source": index["limit_per_source"],
        "sources": index["sources"],
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
    }
    write_json(os.path.join(args.out_dir, "manifest.json"), manifest)
    print(f"wrote sample to {args.out_dir}: {len(index['entries'])} entries")
    for source in SOURCE_ORDER:
        stat = index["sources"][source]
        print(
            f"  {source:7s} collected={stat.get('collected', 0):3d} "
            f"available={stat.get('available', 0):4d} errors={len(stat.get('errors', []))}"
        )
    return 0


def _substring_search(entries, query, limit):
    q = query.casefold()
    matches = []
    for entry in entries:
        haystack = " ".join(
            [
                entry.get("title", ""),
                entry.get("summary", ""),
                entry.get("locator", ""),
                " ".join(entry.get("tags", [])),
            ]
        ).casefold()
        if q in haystack:
            matches.append(entry)
    return matches[:limit]


def cmd_search(args) -> int:
    index = load_index(args.index)
    entries = index.get("entries", [])
    if args.engine == "substring":
        matches = _substring_search(entries, args.query, args.limit)
    else:
        engine = SearchIndex(entries)
        try:
            matches = engine.search(args.query, None, args.limit)
        finally:
            engine.close()
    print(f"{len(matches)} match(es) for {args.query!r}")
    for entry in matches:
        label = SOURCE_LABELS.get(entry["source"], entry["source"])
        print(f"[{label}] {entry['title']}")
        if entry.get("summary"):
            print(f"    {entry['summary']}")
        print(f"    {entry.get('locator') or entry.get('url') or ''}")
    return 0


def cmd_stats(args) -> int:
    index = load_index(args.index)
    print(json.dumps({"generated_at": index.get("generated_at"), "sources": index.get("sources")}, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    collect = subparsers.add_parser("collect", help="collect a full or limited index")
    collect.add_argument("--config")
    collect.add_argument("--out", default="index.json")
    collect.add_argument("--limit", type=int, default=0, help="per-source sample size; 0 = full")
    collect.add_argument("--previous", help="previous index.json, to preserve first_seen")
    collect.add_argument(
        "--sources",
        help="comma-separated subset to refresh (skills,repos,feishu,zspace,local); "
        "the other sources are carried over from --previous",
    )
    collect.set_defaults(func=cmd_collect)

    render = subparsers.add_parser("render", help="render index.json to INDEX.md")
    render.add_argument("--index", default="index.json")
    render.add_argument("--out", default="INDEX.md")
    render.set_defaults(func=cmd_render)

    sample = subparsers.add_parser("sample", help="collect and render a small sample")
    sample.add_argument("--config")
    sample.add_argument("--limit", type=int, default=8)
    sample.add_argument("--out-dir", default="sample")
    sample.set_defaults(func=cmd_sample)

    search = subparsers.add_parser("search", help="search an index (FTS5 + jieba by default)")
    search.add_argument("query")
    search.add_argument("--index", default="index.json")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--engine", choices=["fts", "substring"], default="fts",
                        help="fts: 分词 + BM25；substring: 旧的整串子串匹配")
    search.set_defaults(func=cmd_search)

    stats = subparsers.add_parser("stats", help="show per-source counts")
    stats.add_argument("--index", default="index.json")
    stats.set_defaults(func=cmd_stats)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
