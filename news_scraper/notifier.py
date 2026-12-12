"""이메일 발송. dry-run 이면 실제 발송 대신 .eml / .html 파일로 저장한다."""
from __future__ import annotations

import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from .config import SmtpConfig

log = logging.getLogger(__name__)


def build_message(subject: str, text: str, html_body: str, cfg: SmtpConfig,
                  chart_path: Path | None) -> tuple[EmailMessage, str | None]:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.sender or "news-scraper@example.com"
    msg["To"] = ", ".join(cfg.recipients) or "you@example.com"
    msg.set_content(text)
    cid = None
    if chart_path and chart_path.exists():
        cid_full = make_msgid(domain="news-scraper")
        cid = cid_full[1:-1]
        html_body = html_body.replace("cid:CHART", f"cid:{cid}")
    msg.add_alternative(html_body, subtype="html")
    if cid:
        msg.get_payload()[1].add_related(chart_path.read_bytes(), "image", "png", cid=f"<{cid}>")
    return msg, cid


def send(msg: EmailMessage, cfg: SmtpConfig, dry_run: bool, output_dir: str | Path,
         html_preview: str) -> Path | None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    if dry_run or not cfg.is_complete:
        if not dry_run:
            log.warning(".env 의 SMTP 설정이 비어 있어 dry-run 으로 전환합니다.")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        eml = out / f"email_{stamp}.eml"
        eml.write_bytes(bytes(msg))
        (out / "email_preview.html").write_text(html_preview, encoding="utf-8")
        log.info("[DRY-RUN] 메일을 파일로 저장: %s (미리보기: %s)", eml, out / "email_preview.html")
        return eml
    with smtplib.SMTP(cfg.host, cfg.port, timeout=30) as server:
        server.starttls()
        server.login(cfg.user, cfg.password)
        server.send_message(msg)
    log.info("메일 발송 완료 -> %s", ", ".join(cfg.recipients))
    return None
