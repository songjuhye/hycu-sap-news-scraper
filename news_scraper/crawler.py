"""SAP News Center 최신 글 수집기.

1순위: RSS 피드(https://news.sap.com/feed/)를 feedparser 로 파싱
2순위: RSS 가 실패하면 메인 페이지 HTML 을 BeautifulSoup 으로 파싱 (fallback)
샘플 모드: 저장소에 포함된 sample_data/*.xml 을 읽어 네트워크 없이 테스트
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import feedparser
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; news-scraper/2.0; educational project)",
    "Accept": "application/rss+xml, application/xml, text/html;q=0.9",
}


@dataclass
class Article:
    title: str
    link: str
    published: str  # ISO 8601 (UTC)
    author: str = ""
    categories: list[str] = field(default_factory=list)
    summary: str = ""
    content: str = ""   # 본문 텍스트 (RSS content:encoded, 최대 8000자)
    source: str = "rss"

    def to_dict(self) -> dict:
        return asdict(self)

    def text_of(self, fields: list[str]) -> str:
        """주제별로 지정한 필드(title, summary, categories, content)를 합친 매칭용 텍스트."""
        parts = []
        for f in fields:
            value = getattr(self, f, "")
            parts.append(" ".join(value) if isinstance(value, list) else value)
        return " ".join(parts)


def _clean_html(raw: str) -> str:
    text = BeautifulSoup(raw or "", "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)


def _to_iso(entry) -> str:
    """feedparser entry 의 날짜를 UTC ISO 문자열로 변환."""
    if getattr(entry, "published_parsed", None):
        dt = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
        return dt.isoformat()
    raw = entry.get("published") or entry.get("updated")
    if raw:
        try:
            return parsedate_to_datetime(raw).astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError):
            pass
    return datetime.now(timezone.utc).isoformat()


def parse_feed(content: bytes | str) -> list[Article]:
    """RSS XML 문자열(또는 bytes)을 Article 리스트로 변환."""
    feed = feedparser.parse(content)
    if feed.bozo and not feed.entries:
        raise ValueError(f"RSS 파싱 실패: {feed.bozo_exception}")
    articles = []
    for e in feed.entries:
        articles.append(
            Article(
                title=_clean_html(e.get("title", "")),
                link=e.get("link", ""),
                published=_to_iso(e),
                author=e.get("author", ""),
                categories=[t.get("term", "") for t in e.get("tags", []) if t.get("term")],
                summary=_clean_html(e.get("summary", ""))[:500],
                content=_clean_html(e["content"][0].get("value", ""))[:8000] if e.get("content") else "",
                source="rss",
            )
        )
    return articles


def _get(url: str, timeout: int, retries: int) -> requests.Response:
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout)
            resp.raise_for_status()
            return resp
        except requests.RequestException as err:
            last_err = err
            wait = 2 ** attempt
            log.warning("요청 실패 (%s/%s) %s: %s -> %ss 후 재시도", attempt, retries, url, err, wait)
            if attempt < retries:
                time.sleep(wait)
    raise RuntimeError(f"{url} 요청이 {retries}회 모두 실패했습니다: {last_err}")


def parse_homepage(html: str, base_url: str = "https://news.sap.com/") -> list[Article]:
    """RSS 를 쓸 수 없을 때 메인 페이지에서 기사 링크(/YYYY/MM/slug/)를 추출."""
    soup = BeautifulSoup(html, "html.parser")
    pattern = re.compile(r"https?://news\.sap\.com/(\d{4})/(\d{2})/[^/]+/?$")
    seen, articles = set(), []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        m = pattern.match(href)
        title = a.get_text(" ", strip=True)
        if not m or href in seen or len(title) < 15:
            continue
        seen.add(href)
        year, month = int(m.group(1)), int(m.group(2))
        published = datetime(year, month, 1, tzinfo=timezone.utc).isoformat()
        articles.append(Article(title=title, link=href, published=published, source="html"))
    return articles


def fetch_articles(source_cfg: dict, sample_file: str | Path | None = None) -> list[Article]:
    """최신 기사를 가져온다. sample_file 이 주어지면 네트워크 없이 파일을 읽는다."""
    if sample_file:
        log.info("샘플 피드 사용: %s", sample_file)
        return parse_feed(Path(sample_file).read_bytes())

    timeout = source_cfg.get("timeout_sec", 15)
    retries = source_cfg.get("max_retries", 3)
    try:
        resp = _get(source_cfg["rss_url"], timeout, retries)
        articles = parse_feed(resp.content)
        log.info("RSS 에서 %d건 수집", len(articles))
        return articles
    except Exception as err:  # noqa: BLE001 - fallback 을 위해 넓게 잡음
        log.error("RSS 수집 실패, HTML fallback 시도: %s", err)
    resp = _get(source_cfg["html_url"], timeout, retries)
    articles = parse_homepage(resp.text, source_cfg["html_url"])
    log.info("HTML 에서 %d건 수집", len(articles))
    return articles
