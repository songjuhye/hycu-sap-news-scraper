"""분석 결과로 주제별 트렌드 차트(PNG)와 이메일 본문(HTML/텍스트)을 만든다."""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

from .analyzer import Topic, TopicTrend  # noqa: E402
from .crawler import Article  # noqa: E402

ARROW = {"UP": "▲", "DOWN": "▼", "FLAT": "■", "NEW": "★", "-": "-"}
STAGE_COLOR = {"실제 사용 중": "#2E9E6B", "발표·계획 단계": "#6B7280", "판단 어려움": "#B0B7C3"}

# 그래프 한글 표시용 폰트 (Windows / macOS / Linux 순서로 있는 것 사용)
_KOREAN_FONTS = ["Malgun Gothic", "AppleGothic", "Apple SD Gothic Neo", "NanumGothic",
                 "Noto Sans CJK KR", "Noto Sans KR"]


def _set_korean_font() -> None:
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for name in _KOREAN_FONTS:
        if name in installed:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


@dataclass
class ArticleView:
    """메일에 표시할 기사 한 건 (번역 제목, AI 단계, 성과 문장 포함)."""
    article: Article
    title_ko: str
    stage: str | None = None
    evidence: list[str] = field(default_factory=list)


def make_chart(trends: list[TopicTrend], topics: dict[str, Topic], out_path: str | Path) -> Path:
    _set_korean_font()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 3.6), dpi=120)
    for t in trends:
        days = list(t.daily.keys())
        ax.plot([d[5:] for d in days], list(t.daily.values()), marker="o", linewidth=2,
                label=f"{t.label} (최근 7일 {t.current}건)", color=topics[t.key].color)
    ax.set_title("관심 주제별 일일 기사 수 (최근 14일)")
    ax.set_ylabel("기사 수")
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)
    plt.xticks(rotation=45, fontsize=8)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def build_subject(trends: list[TopicTrend], views: dict[str, list[ArticleView]], as_of: datetime) -> str:
    parts = []
    for t in trends:
        flag = " 급증" if t.is_spike else ""
        parts.append(f"{t.label} {len(views.get(t.key, []))}건{flag}")
    return f"[news-scraper] {as_of:%Y-%m-%d} SAP 뉴스 관심 주제: " + ", ".join(parts)


def build_text(trends, views, topics, as_of) -> str:
    lines = [f"SAP News 관심 주제 리포트 ({as_of:%Y-%m-%d %H:%M} UTC 기준)", ""]
    lines.append("■ 주간 동향 (최근 7일 vs 이전 7일)")
    for t in trends:
        pct = "N/A" if t.change_pct is None else f"{t.change_pct:+.1f}%"
        spike = "  <-- 급증!" if t.is_spike else ""
        lines.append(f"  - {t.label}: {t.current}건 (이전 {t.previous}건, {pct}) {ARROW[t.direction]}{spike}")
    lines.append("")
    for key, items in views.items():
        topic = topics[key]
        lines.append(f"■ {topic.label} — 새 기사 {len(items)}건")
        lines.append(f"  ({topic.question})")
        for v in items:
            a = v.article
            lines.append(f"  * [{a.published[:10]}] {v.title_ko}")
            lines.append(f"    원문: {a.title}")
            if v.stage:
                lines.append(f"    단계: {v.stage}")
            for ev in v.evidence:
                lines.append(f"    성과: \"{ev}\"")
            lines.append(f"    {a.link}")
        lines.append("")
    return "\n".join(lines)


def _item_html(v: ArticleView, key: str) -> str:
    e = html.escape
    a = v.article
    out = (f"<li style='margin-bottom:12px'>"
           f"<a href='{e(a.link)}' style='font-weight:bold;color:#14213D'>{e(v.title_ko)}</a>"
           f"<br><small style='color:#888'>{e(a.published[:10])} · 원문: {e(a.title)}</small>")
    if v.stage:
        color = STAGE_COLOR.get(v.stage, "#999")
        out += (f"<br><span style='display:inline-block;margin-top:3px;padding:1px 8px;border-radius:10px;"
                f"background:{color};color:#fff;font-size:12px'>{e(v.stage)}</span>")
    if key == "customer_case" and a.summary:
        out += f"<br><small style='color:#555'>{e(a.summary[:180])}</small>"
    for ev in v.evidence:
        out += (f"<div style='margin-top:4px;padding:4px 8px;background:#FFF4EA;border-radius:4px;"
                f"font-size:13px;color:#7A3E06'>“{e(ev)}”</div>")
    return out + "</li>"


def build_html(trends, views, topics: dict[str, Topic], as_of, chart_cid: str | None) -> str:
    e = html.escape
    rows = ""
    for t in trends:
        pct = "N/A" if t.change_pct is None else f"{t.change_pct:+.1f}%"
        color = "#c0392b" if t.is_spike else "#333"
        badge = ' <b style="color:#c0392b">급증</b>' if t.is_spike else ""
        cats = ", ".join(f"{e(c)}({n})" for c, n in t.top_categories[:3]) or "-"
        rows += (f"<tr><td style='white-space:nowrap'><b style='color:{topics[t.key].color}'>{e(t.label)}</b></td>"
                 f"<td align='center'>{t.current}</td><td align='center'>{t.previous}</td>"
                 f"<td style='color:{color};white-space:nowrap'>{ARROW[t.direction]} {pct}{badge}</td><td>{cats}</td></tr>")
    sections = ""
    for key, items in views.items():
        topic = topics[key]
        lis = "".join(_item_html(v, key) for v in items) or "<li>새 기사 없음</li>"
        sections += (f"<h3 style='color:{topic.color};margin-bottom:2px'>{e(topic.label)} ({len(items)}건)</h3>"
                     f"<p style='color:#666;margin-top:0;font-size:13px'>{e(topic.question)}</p><ul>{lis}</ul>")
    chart = f"<img src='cid:{chart_cid}' style='max-width:100%'>" if chart_cid else ""
    return f"""<html><body style="font-family:'Malgun Gothic','Apple SD Gothic Neo','Noto Sans CJK KR',sans-serif;max-width:760px">
<h2>SAP News 관심 주제 리포트</h2>
<p style="color:#666">{as_of:%Y-%m-%d %H:%M} UTC 기준 · 출처: <a href="https://news.sap.com/">news.sap.com</a></p>
<h3>주간 동향 (최근 7일 vs 이전 7일)</h3>
<table border="1" cellpadding="6" style="border-collapse:collapse;font-size:14px">
<tr style="background:#f0f3f8;white-space:nowrap"><th>관심 주제</th><th>최근 7일</th><th>이전 7일</th><th>변화</th><th>많이 나온 카테고리</th></tr>
{rows}</table>
{chart}
{sections}
<hr><small style="color:#999">이 메일은 news-scraper가 자동으로 발송했습니다. 한국어 제목은 기계 번역입니다.</small>
</body></html>"""
