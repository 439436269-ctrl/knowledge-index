"""Offline tests for the knowledge-index helpers (no live sources)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ki  # noqa: E402
from adapters.base import (  # noqa: E402
    even_sample,
    make_entry,
    parse_frontmatter,
)
from adapters.repos import web_url  # noqa: E402


class FrontmatterTests(unittest.TestCase):
    def test_basic_fields(self):
        text = "---\nname: demo\ndescription: hello world\n---\n# body\n"
        front = parse_frontmatter(text)
        self.assertEqual(front["name"], "demo")
        self.assertEqual(front["description"], "hello world")

    def test_folded_description(self):
        text = "---\nname: demo\ndescription: >\n  line one\n  line two\n---\n"
        front = parse_frontmatter(text)
        self.assertEqual(front["description"], "line one line two")

    def test_missing_frontmatter(self):
        self.assertEqual(parse_frontmatter("# no front matter\n"), {})

    def test_inline_scalar_with_continuation(self):
        text = (
            "---\nname: demo\ndescription: Use when x\n"
            "  触发词: a、b\n  不适用: c\n---\n"
        )
        front = parse_frontmatter(text)
        self.assertEqual(
            front["description"], "Use when x 触发词: a、b 不适用: c"
        )


class EntryTests(unittest.TestCase):
    def test_id_is_stable_across_title_changes(self):
        first = make_entry("local", "local_doc", "Old title", "C:\\Docs\\a.md")
        second = make_entry("local", "local_doc", "New title", "C:\\Docs\\A.md")
        self.assertEqual(first["id"], second["id"])

    def test_id_differs_by_locator(self):
        first = make_entry("local", "local_doc", "a", "C:\\Docs\\a.md")
        second = make_entry("local", "local_doc", "a", "C:\\Docs\\b.md")
        self.assertNotEqual(first["id"], second["id"])

    def test_required_fields(self):
        entry = make_entry("skills", "skill", "demo", "C:\\skills\\demo", tags=["x"])
        for key in (
            "id",
            "source",
            "kind",
            "title",
            "summary",
            "locator",
            "tags",
            "updated_at",
            "content_hash",
        ):
            self.assertIn(key, entry)
        self.assertEqual(entry["tags"], ["x"])


class SampleTests(unittest.TestCase):
    def test_even_sample_is_deterministic(self):
        items = list(range(100))
        first = even_sample(items, 8)
        second = even_sample(items, 8)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 8)
        self.assertEqual(first[0], 0)
        self.assertEqual(first[-1], 99)

    def test_even_sample_returns_all_when_small(self):
        self.assertEqual(even_sample([1, 2, 3], 8), [1, 2, 3])


class RepoTests(unittest.TestCase):
    def test_web_url_from_scp_syntax(self):
        self.assertEqual(
            web_url("git@github.com:owner/repo.git"),
            "https://github.com/owner/repo",
        )

    def test_web_url_from_https(self):
        self.assertEqual(
            web_url("https://github.com/owner/repo.git"),
            "https://github.com/owner/repo",
        )

    def test_web_url_strips_credentials(self):
        self.assertEqual(
            web_url("https://user:token@github.com/owner/repo.git"),
            "https://github.com/owner/repo",
        )

    def test_web_url_without_remote(self):
        self.assertIsNone(web_url(""))


class RenderTests(unittest.TestCase):
    def test_render_contains_every_source_and_escapes_pipes(self):
        entries = [
            make_entry("skills", "skill", "a|b", "C:\\skills\\a"),
            make_entry("repos", "repo", "r", "<code-root>\\r"),
            make_entry("feishu", "wiki_doc", "doc", "https://my.feishu.cn/wiki/X", url="https://my.feishu.cn/wiki/X"),
            make_entry("zspace", "nas_dir", "dir", "/data/public/dir"),
            make_entry("local", "local_doc", "doc", "D:\\docs\\a.md"),
        ]
        index = {
            "schema": 1,
            "generated_at": "2026-01-01T00:00:00+08:00",
            "mode": "sample",
            "limit_per_source": 8,
            "sources": {
                source: {
                    "enabled": True,
                    "available": 1,
                    "collected": 1,
                    "errors": [],
                    "elapsed_s": 0.0,
                }
                for source in ki.SOURCE_ORDER
            },
            "entries": entries,
        }
        text = ki.render_markdown(index)
        for label in ki.SOURCE_LABELS.values():
            self.assertIn(label, text)
        self.assertNotIn("a|b", text)
        self.assertIn("a／b", text)


class ConfigTests(unittest.TestCase):
    def test_default_config_has_five_sources(self):
        config = ki.load_config(None)
        self.assertEqual(
            set(config["sources"]),
            {"skills", "repos", "feishu", "zspace", "local"},
        )
        self.assertEqual(json.loads(json.dumps(config)), config)


class IncrementalRefreshTests(unittest.TestCase):
    def test_parse_sources_uses_canonical_order(self):
        self.assertEqual(ki.parse_sources("repos,skills"), ["skills", "repos"])
        self.assertIsNone(ki.parse_sources(None))
        self.assertEqual(ki.parse_sources("skills,skills"), ["skills"])
        self.assertEqual(ki.parse_sources(""), None)

    def test_parse_sources_rejects_unknown_name(self):
        with self.assertRaises(SystemExit):
            ki.parse_sources("skills,typo")
        with self.assertRaises(SystemExit):
            ki.parse_sources(",")

    def test_unrefreshed_sources_are_carried_unchanged(self):
        old_skill = make_entry("skills", "skill", "demo", "C:\\skills\\demo")
        old_skill["first_seen"] = "2026-01-01T00:00:00+08:00"
        old_skill["last_seen"] = "2026-01-01T00:00:00+08:00"
        old_repo = make_entry("repos", "repo", "repo", "<code-root>\\repo")
        old_repo["first_seen"] = "2026-02-02T00:00:00+08:00"
        old_repo["last_seen"] = "2026-02-02T00:00:00+08:00"
        previous = {
            "schema": 1,
            "entries": [old_skill, old_repo],
            "sources": {},
        }
        fresh_skill = make_entry("skills", "skill", "new", "C:\\skills\\new")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "index.json"
            path.write_text(json.dumps(previous), encoding="utf-8")
            fake = {
                "skills": lambda settings: ([fresh_skill], [], {"available": 1}),
            }

            def boom(settings):
                raise AssertionError("unselected adapter must not run")

            for source in ("repos", "feishu", "zspace", "local"):
                fake[source] = boom
            with mock.patch.dict(ki.ADAPTERS, fake, clear=True):
                index = ki.build_index(ki.load_config(None), 0, str(path), ["skills"])

        self.assertEqual(index["refreshed_sources"], ["skills"])
        self.assertEqual(
            index["skipped_sources"], ["repos", "feishu", "zspace", "local"]
        )
        by_locator = {entry["locator"]: entry for entry in index["entries"]}
        # Carried entry: the index must not pretend it was re-verified now.
        self.assertEqual(by_locator["<code-root>\\repo"]["last_seen"], old_repo["last_seen"])
        self.assertEqual(by_locator["<code-root>\\repo"]["first_seen"], old_repo["first_seen"])
        self.assertEqual(index["sources"]["repos"]["collected"], 1)
        self.assertTrue(index["sources"]["repos"]["skipped"])
        # Refreshed entry: seen now, so last_seen moves.
        self.assertNotEqual(
            by_locator["C:\\skills\\new"]["last_seen"], old_skill["last_seen"]
        )

    def test_partial_refresh_without_previous_has_empty_skipped_sources(self):
        fresh = make_entry("skills", "skill", "new", "C:\\skills\\new")
        with mock.patch.dict(
            ki.ADAPTERS,
            {"skills": lambda settings: ([fresh], [], {"available": 1})},
            clear=True,
        ):
            index = ki.build_index(ki.load_config(None), 0, None, ["skills"])
        self.assertEqual(index["sources"]["feishu"]["collected"], 0)
        self.assertTrue(index["sources"]["feishu"]["skipped"])
        text = ki.render_markdown(index)
        self.assertIn("本次未刷新", text)
        self.assertIn("增量刷新", text)


if __name__ == "__main__":
    unittest.main()
