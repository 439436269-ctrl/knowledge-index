"""FTS5 + jieba 检索后端。

设计目标：不引入常驻服务、不改变条目模型，只把「拼接字符串子串匹配」换成
「分词 + BM25 排序」；没有 jieba 时退化为中文字 bigram，仍然可用。

用法：
    from search_engine import SearchIndex
    idx = SearchIndex(entries)
    results = idx.search("知识 索引", source="skills", limit=20)

条目结构见 README「条目模型」。返回的是原 dict 的浅拷贝，按相关性降序。
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading

# 中文按字补 token，保证单字查询能命中；这个范围覆盖常用汉字。
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_WORD = re.compile(r"[a-z0-9_]+|[\u3400-\u9fff]+")
_COLUMNS = ("title", "summary", "tags", "locator")
# bm25 权重，按列顺序：id, source, kind, title, summary, tags, locator
_BM25 = "0.0, 0.0, 0.0, 10.0, 4.0, 6.0, 1.0"


def _load_jieba():
    try:
        import jieba

        jieba.setLogLevel(logging.ERROR)
        return jieba
    except ImportError:  # pragma: no cover - 取决于环境
        return None


_jieba = _load_jieba()


def _fallback_tokens(text):
    """无 jieba 时的退化分词：英文按词，中文按字 + bigram。"""
    tokens = []
    for match in _WORD.finditer(text):
        word = match.group()
        if word.isascii():
            tokens.append(word)
        else:
            tokens.extend(word)
            tokens.extend(word[i : i + 2] for i in range(len(word) - 1))
    return tokens


def tokens_for(text, for_query=False):
    """把一段文本切成检索 token（小写、去重、保序）。

    ``for_query=True`` 时不补中文单字：写入侧已经补过，查询侧再补会放宽 AND 条件，
    把「搜索引擎」这种分开出现「索」「引」的文本也召回。
    """
    text = (text or "").casefold()
    if not text:
        return []
    if _jieba is not None:
        toks = [t.strip() for t in _jieba.lcut(text) if t.strip()]
        if not for_query:
            # 补单字，否则「索」这种单字查询命中不了；只在写入侧补
            toks.extend(ch for ch in text if _CJK.match(ch))
    else:
        toks = _fallback_tokens(text)
    return list(dict.fromkeys(toks))


def _match_expr(tokens):
    parts = []
    for token in tokens:
        quoted = '"' + token.replace('"', '""') + '"'
        if token.isascii() and len(token) >= 2:
            quoted += "*"  # 英文前缀：skill -> skills
        parts.append(quoted)
    return " ".join(parts)


class SearchIndex:
    """把条目装进内存 FTS5 表，提供带 BM25 排序的检索。"""

    def __init__(self, entries):
        self.entries = [dict(e) for e in entries]
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.execute(
            "CREATE VIRTUAL TABLE docs USING fts5("
            "id UNINDEXED, source UNINDEXED, kind UNINDEXED, "
            "title, summary, tags, locator, tokenize='unicode61 remove_diacritics 2')"
        )
        self._conn.executemany(
            "INSERT INTO docs(rowid, id, source, kind, title, summary, tags, locator) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(i + 1,) + self._row(e) for i, e in enumerate(self.entries)],
        )
        self._conn.commit()

    @staticmethod
    def _row(entry):
        return (
            str(entry.get("id") or ""),
            str(entry.get("source") or ""),
            str(entry.get("kind") or ""),
            " ".join(tokens_for(entry.get("title"))),
            " ".join(tokens_for(entry.get("summary"))),
            " ".join(tokens_for(" ".join(entry.get("tags") or []))),
            " ".join(tokens_for(entry.get("locator"))),
        )

    def search(self, query, source=None, limit=50):
        limit = max(1, min(int(limit), 500))
        tokens = tokens_for(query)
        with self._lock:
            if not tokens:
                sql = "SELECT rowid FROM docs"
                params = []
                if source and source != "all":
                    sql += " WHERE source = ?"
                    params.append(source)
                sql += " ORDER BY (source = 'manual') DESC, title LIMIT ?"
                params.append(limit)
                rows = self._conn.execute(sql, params).fetchall()
                return [self.entries[r[0] - 1] for r in rows]
            sql = (
                "SELECT rowid, bm25(docs, %s) AS rank FROM docs "
                "WHERE docs MATCH ?" % _BM25
            )
            params = [_match_expr(tokens)]
            if source and source != "all":
                sql += " AND source = ?"
                params.append(source)
            sql += " ORDER BY rank LIMIT ?"
            params.append(limit)
            rows = self._conn.execute(sql, params).fetchall()
        return [self.entries[r[0] - 1] for r in rows]

    def total(self, query, source=None):
        """命中总数（不受 limit 截断）。"""
        tokens = tokens_for(query)
        with self._lock:
            if not tokens:
                sql = "SELECT COUNT(*) FROM docs"
                params = []
                if source and source != "all":
                    sql += " WHERE source = ?"
                    params.append(source)
                return self._conn.execute(sql, params).fetchone()[0]
            sql = "SELECT COUNT(*) FROM docs WHERE docs MATCH ?"
            params = [_match_expr(tokens)]
            if source and source != "all":
                sql += " AND source = ?"
                params.append(source)
            return self._conn.execute(sql, params).fetchone()[0]

    def close(self):
        with self._lock:
            self._conn.close()
