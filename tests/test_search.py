"""FTS5 + jieba 检索后端的离线测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import search_engine  # noqa: E402
from search_engine import SearchIndex, tokens_for  # noqa: E402

ENTRIES = [
    {
        "id": "skills:a",
        "source": "skills",
        "kind": "skill",
        "title": "知识索引服务",
        "summary": "启动 serve-index.py 后用页面或 API 检索",
        "locator": "C:\\skills\\knowledge-index-service",
        "tags": ["索引"],
    },
    {
        "id": "skills:b",
        "source": "skills",
        "kind": "skill",
        "title": "feishu-notify",
        "summary": "发飞书消息并把结果归档",
        "locator": "C:\\skills\\feishu-notify",
        "tags": ["飞书"],
    },
    {
        "id": "skills:d",
        "source": "skills",
        "kind": "skill",
        "title": "skills-registry",
        "summary": "技能清单",
        "locator": "C:\\skills\\registry",
        "tags": [],
    },
    {
        "id": "manual:c",
        "source": "manual",
        "kind": "manual",
        "title": "手工条目",
        "summary": "知识 索引 手工记录",
        "locator": "D:\\notes\\manual.md",
        "tags": [],
    },
]


class TokenTests(unittest.TestCase):
    def test_chinese_is_segmented(self):
        tokens = tokens_for("知识索引服务")
        self.assertIn("索引", tokens)
        self.assertIn("知识", tokens)

    def test_single_char_is_indexed(self):
        self.assertIn("索", tokens_for("知识索引服务"))

    def test_fallback_without_jieba_uses_bigrams(self):
        with mock.patch.object(search_engine, "_jieba", None):
            tokens = tokens_for("知识索引")
        self.assertIn("索引", tokens)
        self.assertIn("知识", tokens)

    def test_english_survives(self):
        self.assertIn("dsh", tokens_for("DSH-agent"))


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.index = SearchIndex(ENTRIES)

    def tearDown(self):
        self.index.close()

    def titles(self, query, **kwargs):
        return [e["title"] for e in self.index.search(query, **kwargs)]

    def test_chinese_query_hits(self):
        self.assertIn("知识索引服务", self.titles("索引"))
        self.assertIn("手工条目", self.titles("索引"))

    def test_title_hit_ranks_before_summary_hit(self):
        titles = self.titles("索引")
        self.assertEqual(titles[0], "知识索引服务")

    def test_english_prefix(self):
        self.assertIn("skills-registry", self.titles("skill"))

    def test_source_filter(self):
        self.assertEqual(self.titles("索引", source="manual"), ["手工条目"])

    def test_empty_query_lists_manual_first(self):
        self.assertEqual(self.titles("")[0], "手工条目")

    def test_limit(self):
        self.assertLessEqual(len(self.titles("索引", limit=1)), 1)

    def test_no_hit(self):
        self.assertEqual(self.titles("不存在的词xyz"), [])

    def test_total_is_not_truncated(self):
        self.assertEqual(self.index.total("索引"), 2)
        self.assertEqual(self.index.total(""), 4)


if __name__ == "__main__":
    unittest.main()
