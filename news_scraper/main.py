"""news-scraper CLI 진입점.

  python -m news_scraper run                     # 실제 사이트 수집 1회 + 메일 발송(.env 필요)
  python -m news_scraper run --dry-run           # 메일을 output/ 에 파일로 저장
  python -m news_scraper run --sample --dry-run  # 네트워크/계정 없이 샘플 데이터로 전체 흐름 테스트
  python -m news_scraper schedule --interval 60  # 60분마다 반복 실행
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from . import report
from .analyzer import StageClassifier, TopicMatcher, analyze_trends, extract_evidence
from .config import ROOT, load_settings, load_smtp_config
from .crawler import fetch_articles
from .notifier import build_message, send
from .storage import Storage
from .translator import TitleTranslator

SAMPLE_FEED = ROOT / "sample_data" / "sap_news_feed_sample.xml"
SAMPLE_TRANSLATIONS = ROOT / "sample_data" / "translations_ko.json"
log = logging.getLogger("news_scraper")


def setup_logging(log_file: str, verbose: bool = False) -> None:
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format=fmt,
        handlers=[logging.FileHandler(log_file, encoding="utf-8"), logging.StreamHandler()],
        force=True,
    )
    for noisy in ("matplotlib", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def run_once(settings: dict, sample: bool, dry_run: bool, always_email: bool,
             db_path: str | None = None, no_translate: bool = False) -> dict:
    paths = settings["paths"]
    out_dir = Path(paths["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) 수집
    articles = fetch_articles(settings["source"], SAMPLE_FEED if sample else None)
    log.info("수집된 기사 %d건", len(articles))

    # 2) 주제 분류 + 저장(중복 제거)
    matcher = TopicMatcher(settings["topics"])
    topics = matcher.topics
    labels = matcher.labels()
    topic_map = matcher.match_articles(articles)
    store = Storage(db_path or paths["db"])
    new_articles = store.save_new(articles, topic_map)
    log.info("신규 기사 %d건", len(new_articles))

    # 3) 새 기사 중 관심 주제에 해당하는 것만 제목 번역 + 단계/성과 정리
    t_cfg = settings.get("translation", {})
    translator = TitleTranslator(
        paths["translation_cache"], enabled=t_cfg.get("enabled", True) and not no_translate,
        backend=t_cfg.get("backend", "google"), target_lang=t_cfg.get("target_lang", "ko"),
        seed_files=[SAMPLE_TRANSLATIONS] if sample else None,
    )
    stage_clf = StageClassifier(settings.get("ai_stage", {}))
    views: dict[str, list[report.ArticleView]] = {k: [] for k in topics}
    for a in new_articles:
        keys = topic_map.get(a.link, [])
        if not keys:
            continue
        title_ko = translator.translate(a.title)
        store.update_title_ko(a.link, title_ko)
        for k in keys:
            views[k].append(report.ArticleView(
                article=a,
                title_ko=title_ko,
                stage=stage_clf.classify(a) if k == "ai_automation" else None,
                evidence=extract_evidence(a, topics[k]) if k == "outcome" else [],
            ))
    translator.save()
    for k, items in views.items():
        log.info("  신규 [%s] 기사: %d건", labels[k], len(items))
    rows = store.all_rows()

    # 4) 주간 동향 (샘플 모드는 결과 재현을 위해 가장 최근 기사 시각을 기준으로)
    if sample and rows:
        as_of = max(datetime.fromisoformat(r["published"]) for r in rows)
    else:
        as_of = datetime.now(timezone.utc)
    a_cfg = settings["analysis"]
    trends = analyze_trends(rows, labels, as_of, a_cfg["window_days"],
                            a_cfg["spike_threshold_pct"], a_cfg["min_count_for_spike"])
    for t in trends:
        pct = "N/A" if t.change_pct is None else f"{t.change_pct:+.1f}%"
        log.info("  [주간 동향] %s: 최근7일=%d 이전7일=%d 변화=%s 급증=%s",
                 t.label, t.current, t.previous, pct, t.is_spike)

    # 5) 결과 저장 (JSON)
    result = {
        "as_of": as_of.isoformat(),
        "collected": len(articles),
        "new": len(new_articles),
        "new_by_topic": {
            labels[k]: [{"title_ko": v.title_ko, "title": v.article.title, "link": v.article.link,
                         "published": v.article.published, "ai_stage": v.stage, "evidence": v.evidence}
                        for v in items]
            for k, items in views.items()
        },
        "weekly_trends": [{**asdict(t), "daily": t.daily} for t in trends],
    }
    (out_dir / "latest_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "articles.json").write_text(
        json.dumps([a.to_dict() for a in articles], ensure_ascii=False, indent=2), encoding="utf-8")

    # 6) 알림: 새 주제 기사가 있거나, 오늘 처음 감지된 급증이 있으면 메일
    #    (급증은 하루 한 번만 알려서 매시간 같은 메일이 반복되지 않게 함)
    new_spikes = [t.key for t in trends
                  if t.is_spike and store.mark_alert(f"spike:{t.key}:{as_of.date()}")]
    store.close()
    has_news = any(views.values()) or bool(new_spikes)
    if not has_news and not always_email:
        log.info("관심 주제에 해당하는 새 기사가 없어 메일을 보내지 않습니다.")
        return result

    chart = report.make_chart(trends, topics, out_dir / "trend_chart.png")
    subject = report.build_subject(trends, views, as_of)
    text = report.build_text(trends, views, topics, as_of)
    html_mail = report.build_html(trends, views, topics, as_of, chart_cid="CHART")
    html_preview = html_mail.replace("cid:CHART", "trend_chart.png")
    smtp = load_smtp_config()
    msg, _ = build_message(subject, text, html_mail, smtp, chart)
    send(msg, smtp, dry_run, out_dir, html_preview)
    log.info("메일 제목: %s", subject)
    return result


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="news_scraper", description="SAP News 관심 주제 동향 이메일 알림")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("run", "schedule"):
        sp = sub.add_parser(name)
        sp.add_argument("--sample", action="store_true", help="샘플 RSS 파일 사용 (네트워크 불필요)")
        sp.add_argument("--dry-run", action="store_true", help="메일을 보내지 않고 output/ 에 저장")
        sp.add_argument("--always-email", action="store_true", help="새 기사가 없어도 메일 작성")
        sp.add_argument("--no-translate", action="store_true", help="제목 번역 끄기 (원문 표시)")
        sp.add_argument("--config", help="설정 파일 경로 (기본: config/settings.json)")
        sp.add_argument("--db", help="SQLite 경로 덮어쓰기")
        sp.add_argument("-v", "--verbose", action="store_true")
        if name == "schedule":
            sp.add_argument("--interval", type=int, help="실행 간격(분)")
            sp.add_argument("--max-runs", type=int, default=0, help="0이면 무한 반복")
    args = p.parse_args(argv)

    settings = load_settings(args.config)
    setup_logging(settings["paths"]["log_file"], args.verbose)

    def once():
        run_once(settings, args.sample, args.dry_run, args.always_email, args.db, args.no_translate)

    if args.cmd == "run":
        once()
        return

    interval = args.interval or settings["schedule"]["interval_minutes"]
    n = 0
    log.info("스케줄 모드 시작: %d분 간격", interval)
    while True:
        n += 1
        log.info("===== %d회차 실행 =====", n)
        try:
            once()
        except Exception:  # noqa: BLE001 - 한 번 실패해도 스케줄러는 계속
            log.exception("실행 중 오류 발생, 다음 주기에 재시도")
        if args.max_runs and n >= args.max_runs:
            break
        time.sleep(interval * 60)


if __name__ == "__main__":
    main()
