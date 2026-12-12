"""기사 제목 한국어 번역.

1) 캐시(JSON)에 있으면 그대로 사용  ->  같은 제목을 다시 번역하지 않음
2) 없으면 deep-translator 의 GoogleTranslator 로 번역 (API 키 불필요)
3) 번역이 실패하면(네트워크 오류 등) 원문 제목을 그대로 사용
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


class TitleTranslator:
    def __init__(self, cache_path: str | Path, enabled: bool = True, backend: str = "google",
                 target_lang: str = "ko", seed_files: list[str | Path] | None = None):
        self.cache_path = Path(cache_path)
        self.enabled = enabled
        self.backend = backend
        self.target_lang = target_lang
        self.cache: dict[str, str] = {}
        for f in [*(seed_files or []), self.cache_path]:
            if Path(f).exists():
                self.cache.update(json.loads(Path(f).read_text(encoding="utf-8")))
        self._engine = None
        self._failed = False

    def _get_engine(self):
        if self._engine is None:
            from deep_translator import GoogleTranslator
            self._engine = GoogleTranslator(source="en", target=self.target_lang)
        return self._engine

    def translate(self, text: str) -> str:
        if not text:
            return text
        if text in self.cache:
            return self.cache[text]
        if not self.enabled or self.backend == "none" or self._failed:
            return text
        try:
            result = self._get_engine().translate(text)
        except Exception as err:  # noqa: BLE001 - 번역 실패가 전체 실행을 막지 않도록
            log.warning("번역 실패, 이번 실행은 원문 제목을 사용합니다: %s", err)
            self._failed = True  # 같은 실행에서 계속 시도해 시간 낭비하지 않음
            return text
        if result:
            self.cache[text] = result
            return result
        return text

    def save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=2), encoding="utf-8")
