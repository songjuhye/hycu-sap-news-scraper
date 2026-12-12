from datetime import datetime, timezone
from pathlib import Path

import pytest

from news_scraper.analyzer import (STAGE_ANNOUNCED, STAGE_IN_USE, StageClassifier, TopicMatcher,
                                   analyze_trends, extract_evidence)
from news_scraper.config import load_settings
from news_scraper.crawler import Article, parse_feed, parse_homepage
from news_scraper.storage import Storage
from news_scraper.translator import TitleTranslator

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_data" / "sap_news_feed_sample.xml"
SETTINGS = load_settings()


@pytest.fixture(scope="module")
def matcher():
    return TopicMatcher(SETTINGS["topics"])


def art(title="", summary="", categories=None, content=""):
    return Article(title, "https://x/" + title[:10], "2026-11-24T00:00:00+00:00",
                   categories=categories or [], summary=summary, content=content)


@pytest.mark.parametrize("article,expected", [
    (art("Takeda Turns to SAP S/4HANA"), ["customer_case"]),
    (art("Retailer went live with SAP in 12 weeks"), ["customer_case"]),
    (art("Store opening", categories=["Customers"]), ["customer_case"]),
    (art("How AI Is Reshaping the Developer Role"), ["ai_automation"]),
    (art("Joule agents automate invoice matching"), ["ai_automation"]),
    (art("Supply chain news", content="The team reduced processing times by 32%."), ["outcome"]),
    # 오탐 방지 케이스
    (art("Developers define every implementation step"), []),      # implementation != implemented
    (art("The CEO SAID supply chains must remain resilient"), []),  # SAID 속 AI
    (art("Maintain and train your staff"), []),                      # maintain 속 ai
    (art("Youth jobs fell 19% behind"), []),                         # 숫자(%)만으로는 성과로 보지 않음
])
def test_topic_matching(matcher, article, expected):
    assert matcher.match(article) == expected


def test_ai_matched_only_in_title_summary_not_body(matcher):
    # AI 주제는 본문(content)을 보지 않음: SAP 기사 본문엔 거의 항상 AI 가 나와서 전부 매칭되기 때문
    assert matcher.match(art("Quarterly results", content="We invest in AI.")) == []


def test_stage_classifier():
    clf = StageClassifier(SETTINGS["ai_stage"])
    assert clf.classify(art("Nestle uses Joule Assistants in production")) == STAGE_IN_USE
    assert clf.classify(art("SAP announces new AI agents that will launch next year")) == STAGE_ANNOUNCED


def test_extract_evidence_prefers_numbers(matcher):
    a = art("x", content="Costs were reduced slightly. Processing time was reduced by 32% in one year.")
    ev = extract_evidence(a, matcher.topics["outcome"])
    assert ev[0].startswith("Processing time was reduced by 32%")


def test_translator_uses_cache_and_falls_back(tmp_path):
    seed = tmp_path / "seed.json"
    seed.write_text('{"Hello": "안녕하세요"}', encoding="utf-8")
    tr = TitleTranslator(tmp_path / "cache.json", enabled=False, seed_files=[seed])
    assert tr.translate("Hello") == "안녕하세요"
    assert tr.translate("Not cached") == "Not cached"  # 번역 꺼짐/실패 시 원문 유지


def test_parse_sample_feed():
    arts = parse_feed(SAMPLE.read_bytes())
    assert len(arts) == 14
    assert arts[0].published.startswith("2026-11-24T14:00")
    concur = next(a for a in arts if "49ers" in a.title)
    assert "32%" in concur.content


def test_homepage_fallback():
    html = """<html><body>
    <a href="https://news.sap.com/2026/11/sap-completes-acquisition-of-techwolf/">SAP Completes Acquisition of TechWolf</a>
    <a href="https://news.sap.com/2026/11/sap-completes-acquisition-of-techwolf/">SAP Completes Acquisition of TechWolf</a>
    <a href="https://news.sap.com/tags/ai/">AI</a>
    </body></html>"""
    assert [a.title for a in parse_homepage(html)] == ["SAP Completes Acquisition of TechWolf"]


def test_dedupe_and_spike_alert_once(tmp_path):
    store = Storage(tmp_path / "t.db")
    a = art("AI news")
    assert len(store.save_new([a], {a.link: ["ai_automation"]})) == 1
    assert len(store.save_new([a], {a.link: ["ai_automation"]})) == 0
    assert store.mark_alert("spike:ai_automation:2026-11-24") is True
    assert store.mark_alert("spike:ai_automation:2026-11-24") is False
    store.close()


def test_trend_window():
    rows = [{"title": f"t{i}", "link": f"l{i}", "published": f"2026-11-{d:02d}T10:00:00+00:00",
             "categories": [], "topics": ["outcome"]} for i, d in enumerate([24, 23, 22, 21, 12])]
    as_of = datetime(2026, 11, 24, 12, tzinfo=timezone.utc)
    (t,) = analyze_trends(rows, {"outcome": "성과·효과"}, as_of, 7, 50, 3)
    assert (t.current, t.previous, t.change_pct, t.is_spike) == (4, 1, 300.0, True)
    assert len(t.daily) == 14
