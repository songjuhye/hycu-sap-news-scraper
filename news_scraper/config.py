"""설정 파일(config/settings.json)과 환경변수(.env)를 읽어오는 모듈."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS = ROOT / "config" / "settings.json"


@dataclass
class SmtpConfig:
    host: str = ""
    port: int = 587
    user: str = ""
    password: str = ""
    sender: str = ""
    recipients: list[str] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        return all([self.host, self.user, self.password, self.sender, self.recipients])


def load_settings(path: str | Path | None = None) -> dict:
    path = Path(path) if path else DEFAULT_SETTINGS
    with open(path, encoding="utf-8") as f:
        settings = json.load(f)
    # 상대 경로는 프로젝트 루트 기준으로 변환
    for key, value in settings.get("paths", {}).items():
        p = Path(value)
        settings["paths"][key] = str(p if p.is_absolute() else ROOT / p)
    return settings


def load_smtp_config() -> SmtpConfig:
    load_dotenv(ROOT / ".env")
    recipients = [r.strip() for r in os.getenv("EMAIL_TO", "").split(",") if r.strip()]
    return SmtpConfig(
        host=os.getenv("SMTP_HOST", ""),
        port=int(os.getenv("SMTP_PORT", "587")),
        user=os.getenv("SMTP_USER", ""),
        password=os.getenv("SMTP_PASSWORD", ""),
        sender=os.getenv("EMAIL_FROM", os.getenv("SMTP_USER", "")),
        recipients=recipients,
    )
