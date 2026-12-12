"""SQLite 저장소: 중복 기사 제거 + 키워드 추세 분석용 이력 보관."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .crawler import Article

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    link        TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    published   TEXT NOT NULL,
    author      TEXT,
    categories  TEXT,
    summary     TEXT,
    title_ko    TEXT,
    topics      TEXT,
    source      TEXT,
    first_seen  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_published ON articles(published);
CREATE TABLE IF NOT EXISTS alerts (
    alert_key  TEXT PRIMARY KEY,
    sent_at    TEXT NOT NULL
);
"""


class Storage:
    def __init__(self, db_path: str | Path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def save_new(self, articles: list[Article], topic_map: dict[str, list[str]],
                 titles_ko: dict[str, str] | None = None) -> list[Article]:
        """처음 보는 기사만 저장하고 그 목록을 돌려준다."""
        now = datetime.now(timezone.utc).isoformat()
        new = []
        for a in articles:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    a.link, a.title, a.published, a.author,
                    json.dumps(a.categories, ensure_ascii=False), a.summary,
                    (titles_ko or {}).get(a.link, ""),
                    json.dumps(topic_map.get(a.link, []), ensure_ascii=False),
                    a.source, now,
                ),
            )
            if cur.rowcount:
                new.append(a)
        self.conn.commit()
        return new

    def update_title_ko(self, link: str, title_ko: str) -> None:
        self.conn.execute("UPDATE articles SET title_ko = ? WHERE link = ?", (title_ko, link))
        self.conn.commit()

    def all_rows(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM articles ORDER BY published DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["categories"] = json.loads(d["categories"] or "[]")
            d["topics"] = json.loads(d["topics"] or "[]")
            out.append(d)
        return out

    def mark_alert(self, key: str) -> bool:
        """같은 알림(예: 'spike:outcome:2026-11-24')을 처음 기록하면 True, 이미 있으면 False."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO alerts VALUES (?, ?)",
            (key, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()
        return bool(cur.rowcount)

    def close(self):
        self.conn.close()
