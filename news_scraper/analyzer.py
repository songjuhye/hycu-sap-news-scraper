"""관심 주제 매칭, AI 도입 단계 판별, 성과 문장 추출, 주간 동향 분석."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .crawler import Article


def _compile(patterns: list[str], case_sensitive: set[str] | None = None) -> list[re.Pattern]:
    case_sensitive = case_sensitive or set()
    return [re.compile(p, 0 if p in case_sensitive else re.IGNORECASE) for p in patterns]


@dataclass
class Topic:
    key: str
    label: str
    question: str
    color: str
    fields: list[str]
    patterns: list[re.Pattern]
    categories: set[str]

    def matches(self, article: Article) -> bool:
        if self.categories & {c.lower() for c in article.categories}:
            return True
        text = article.text_of(self.fields)
        return any(p.search(text) for p in self.patterns)


class TopicMatcher:
    """settings.json 의 topics 설정으로 기사를 주제별로 분류."""

    def __init__(self, topic_cfg: dict):
        self.topics: dict[str, Topic] = {}
        for key, cfg in topic_cfg.items():
            self.topics[key] = Topic(
                key=key,
                label=cfg.get("label", key),
                question=cfg.get("question", ""),
                color=cfg.get("color", "#333333"),
                fields=cfg.get("fields", ["title", "summary", "categories"]),
                patterns=_compile(cfg.get("patterns", []), set(cfg.get("case_sensitive_patterns", []))),
                categories={c.lower() for c in cfg.get("categories", [])},
            )

    def match(self, article: Article) -> list[str]:
        return [k for k, t in self.topics.items() if t.matches(article)]

    def match_articles(self, articles: list[Article]) -> dict[str, list[str]]:
        return {a.link: self.match(a) for a in articles}

    def labels(self) -> dict[str, str]:
        return {k: t.label for k, t in self.topics.items()}


# ---------- AI 도입 단계 ----------
STAGE_IN_USE, STAGE_ANNOUNCED, STAGE_UNKNOWN = "실제 사용 중", "발표·계획 단계", "판단 어려움"


class StageClassifier:
    """'발표 단계인가, 실제 사용 중인가?'를 단서 단어 개수로 간단히 판별."""

    def __init__(self, stage_cfg: dict):
        self.in_use = _compile(stage_cfg.get("in_use", []))
        self.announced = _compile(stage_cfg.get("announced", []))

    def classify(self, article: Article) -> str:
        text = article.text_of(["title", "summary", "content"])
        used = sum(len(p.findall(text)) for p in self.in_use)
        announced = sum(len(p.findall(text)) for p in self.announced)
        if used == announced:
            return STAGE_UNKNOWN
        return STAGE_IN_USE if used > announced else STAGE_ANNOUNCED


# ---------- 성과 문장 ----------
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
_PERCENT = re.compile(r"\d+(\.\d+)?\s?(%|percent)", re.IGNORECASE)


def extract_evidence(article: Article, topic: Topic, max_sentences: int = 2) -> list[str]:
    """성과 키워드가 들어간 문장을 찾아 숫자(%)가 있는 문장을 우선으로 돌려준다."""
    text = article.text_of(["summary", "content"])
    hits = []
    for sent in _SENT_SPLIT.split(text):
        sent = sent.strip()
        if 20 <= len(sent) <= 300 and any(p.search(sent) for p in topic.patterns):
            hits.append(sent)
    hits.sort(key=lambda s: 0 if _PERCENT.search(s) else 1)
    seen, out = set(), []
    for h in hits:
        if h not in seen:
            seen.add(h)
            out.append(h)
    return out[:max_sentences]


# ---------- 주간 동향 ----------
@dataclass
class TopicTrend:
    key: str
    label: str
    current: int            # 최근 window_days 일 동안 해당 주제 기사 수
    previous: int           # 그 이전 window_days 일 동안 기사 수
    change_pct: float | None
    is_spike: bool
    daily: dict[str, int] = field(default_factory=dict)
    top_categories: list[tuple[str, int]] = field(default_factory=list)

    @property
    def direction(self) -> str:
        if self.change_pct is None:
            return "NEW" if self.current else "-"
        if self.change_pct > 0:
            return "UP"
        if self.change_pct < 0:
            return "DOWN"
        return "FLAT"


def _parse(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def analyze_trends(rows: list[dict], topics: dict[str, str], as_of: datetime,
                   window_days: int = 7, spike_threshold_pct: float = 50,
                   min_count_for_spike: int = 3) -> list[TopicTrend]:
    """DB 에 쌓인 기사(rows)로 주제별 최근/이전 기간 비교. topics = {key: label}"""
    cur_start = as_of - timedelta(days=window_days)
    prev_start = cur_start - timedelta(days=window_days)
    trends = []
    for key, label in topics.items():
        current = previous = 0
        daily: dict[str, int] = defaultdict(int)
        cats: Counter = Counter()
        for r in rows:
            if key not in r["topics"]:
                continue
            ts = _parse(r["published"])
            if cur_start < ts <= as_of:
                current += 1
                cats.update(r["categories"])
            elif prev_start < ts <= cur_start:
                previous += 1
            if prev_start < ts <= as_of:
                daily[ts.date().isoformat()] += 1
        change = None if previous == 0 else round((current - previous) / previous * 100, 1)
        spike = current >= min_count_for_spike and (
            (change is not None and change >= spike_threshold_pct) or previous == 0
        )
        filled = {}
        for i in range(window_days * 2):
            d = (prev_start + timedelta(days=i + 1)).date().isoformat()
            filled[d] = daily.get(d, 0)
        trends.append(TopicTrend(key, label, current, previous, change, spike, filled, cats.most_common(5)))
    return trends
