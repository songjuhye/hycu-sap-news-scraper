# news-scraper

[SAP News Center](https://news.sap.com/)의 최신 기사를 주기적으로 수집해서 **3가지 관심 주제**(기업 활용 사례, AI·업무 자동화, 성과·효과)로 분류하고, 주제별 새 기사(한국어 번역 제목)와 주간 동향을 **이메일**로 알려주는 Python 프로젝트입니다.

![이메일 알림 미리보기](docs/images/email_preview.png)

## 1. 프로젝트 개요

| 항목 | 내용 |
|---|---|
| 수집 대상 | SAP News Center (`https://news.sap.com/feed/` RSS, 실패 시 메인 페이지 HTML) |
| 관심 주제 | 기업 활용 사례 · AI·업무 자동화 · 성과·효과 (`config/settings.json`에서 수정 가능) |
| 분석 | 주제별 신규 기사, 최근 7일 vs 이전 7일 증감률, 급증 감지, AI 도입 단계 판별, 성과 문장 추출 |
| 번역 | 기사 제목을 한국어로 번역 (deep-translator, API 키 불필요, 번역 결과 캐시) |
| 알림 | SMTP 이메일 (HTML 본문 + 주제별 트렌드 차트 이미지) |
| 주기 실행 | 내장 스케줄러(`schedule` 명령) 또는 Windows 작업 스케줄러 / cron |
| 저장 | SQLite(`data/news_scraper.db`)로 중복 기사 제거와 이력 관리 |

### 관심 주제와 수집 키워드

| 관심 주제 | 메일에서 알고 싶은 것 | 매칭 키워드 (영어) | 매칭 범위 |
|---|---|---|---|
| **기업 활용 사례** | 어느 기업이 어떤 문제를 해결하려고 무엇을 도입했나? | customer story, customer spotlight, implemented, went live, go-live, rollout, turns to, selects + 카테고리 `Customers` | 제목, 요약, 카테고리, 본문 |
| **AI·업무 자동화** | AI가 구체적으로 어떤 일을 돕나? 발표 단계인가, 실제 사용 중인가? | artificial intelligence, business AI, generative AI, AI agent, Joule, automation, AI + 카테고리 `Artificial Intelligence` | 제목, 요약, 카테고리 |
| **성과·효과** | 도입 후 처리 시간, 비용, 정확도 등에 어떤 변화가 있었나? | reduced, time savings, productivity, accuracy, cost savings, saved, faster, efficiency | 제목, 요약, 본문 |

## 2. 주요 기능

- **RSS 우선 수집 + HTML fallback**: RSS가 안 되면 메인 페이지에서 `/YYYY/MM/기사/` 링크를 추출합니다. 요청이 실패하면 2초, 4초 간격으로 최대 3회 재시도합니다.
- **주제별 분류**: 단어 경계 정규식(`\bimplemented\b`, `\bAI\b` 등)으로 `implementation`, `said`, `maintain` 같은 단어를 잘못 잡지 않습니다. 주제마다 검사할 범위(제목/요약/카테고리/본문)를 다르게 설정합니다.
- **제목 한국어 번역**: 메일에는 번역된 제목을 크게, 원문 제목을 작게 함께 보여줍니다. 한 번 번역한 제목은 `data/translations_ko.json`에 저장해서 다시 번역하지 않고, 번역이 실패하면 원문 제목을 그대로 씁니다.
- **AI 도입 단계 표시**: AI·업무 자동화 기사마다 `실제 사용 중` / `발표·계획 단계` / `판단 어려움` 배지를 붙입니다. (uses, went live, pilot 같은 단어와 announces, will, launch 같은 단어의 개수를 비교)
- **성과 문장 추출**: 성과·효과 기사 본문에서 "reduced ... by 32%"처럼 성과 키워드가 들어간 문장을 찾아, 숫자(%)가 있는 문장을 우선으로 인용합니다.
- **주간 동향 + 그래프**: 주제별로 최근 7일과 이전 7일 기사 수를 비교하고, 기준(50% 이상 증가, 3건 이상)을 넘으면 "급증"으로 표시합니다. 14일 추이 그래프를 메일에 넣습니다.
- **중복 알림 방지**: 이미 본 기사는 다시 알리지 않고, 급증 알림은 하루 한 번만 보냅니다.
- **dry-run / 샘플 모드**: 메일 계정이나 네트워크 없이도 샘플 데이터로 전체 흐름을 테스트하고, 메일은 `output/`에 파일로 저장합니다.

## 3. 시스템 구조

```
            ┌────────────┐   RSS/HTML    ┌───────────────┐
 schedule ─▶│ crawler.py │──────────────▶│ analyzer.py   │  주제 분류 (정규식 + 카테고리)
 (N분마다)  └────────────┘   Article[]   └──────┬────────┘
                                                │ topic_map
                                         ┌──────▼────────┐
                                         │ storage.py    │  SQLite: 중복 제거, 이력, 알림 기록
                                         └──────┬────────┘
                                                │ 새 기사
                     ┌──────────────────────────┼──────────────────────────┐
              ┌──────▼────────┐          ┌──────▼────────┐          ┌──────▼────────┐
              │ translator.py │          │ analyzer.py   │          │ analyzer.py   │
              │ 제목 한국어    │          │ AI 도입 단계   │          │ 주간 동향·급증 │
              └──────┬────────┘          │ 성과 문장 추출 │          └──────┬────────┘
                     └──────────────────▶└──────┬────────┘◀─────────────────┘
                                         ┌──────▼────────┐
                                         │ report.py     │  주제별 차트 PNG, HTML/텍스트 본문
                                         └──────┬────────┘
                                         ┌──────▼────────┐
                                         │ notifier.py   │  SMTP 발송 또는 dry-run 파일 저장
                                         └───────────────┘
```

```
news-scraper/
├── news_scraper/          # 소스 코드
│   ├── main.py            # CLI (run / schedule)
│   ├── crawler.py         # RSS·HTML 수집
│   ├── analyzer.py        # 주제 분류, AI 단계, 성과 문장, 주간 동향
│   ├── translator.py      # 제목 한국어 번역 + 캐시
│   ├── storage.py         # SQLite 저장소
│   ├── report.py          # 차트, 이메일 본문 생성
│   ├── notifier.py        # SMTP / dry-run
│   └── config.py          # settings.json, .env 로딩
├── config/settings.json   # 관심 주제, 키워드, 분석 기준, 실행 주기
├── sample_data/           # 샘플 RSS, 번역 캐시, 실행 로그, 결과 JSON, 메일 샘플
├── tests/test_core.py     # pytest 단위 테스트 (18개)
├── docs/                  # 발표 자료(PPTX, PDF), 결과 화면 캡처
├── .env.example           # SMTP 설정 예시
└── requirements.txt
```

## 4. 개발 환경

| 항목 | 버전 / 내용 |
|---|---|
| OS | Windows 10/11, macOS, Linux 모두 가능 |
| Python | 3.10 이상 (3.13에서 개발·테스트) |
| 주요 패키지 | requests, feedparser, beautifulsoup4, deep-translator, python-dotenv, matplotlib, pytest |
| 메일 | Gmail 등 SMTP 서버 (Gmail은 앱 비밀번호 필요) |
| 기타 | Git, 인터넷 연결 (실제 수집과 번역 시) |

## 5. 프로젝트 실행 방법 (단계별)

아래 명령에서 `Windows`와 `macOS/Linux`가 다른 곳은 따로 적었습니다.

### 1단계. Python 설치 확인

```bash
python --version        # Python 3.10 이상이면 OK (macOS/Linux는 python3 --version)
```

없다면 [python.org](https://www.python.org/downloads/)에서 설치합니다. Windows는 설치 화면에서 **"Add python.exe to PATH"** 를 체크하세요.

### 2단계. 저장소 내려받기

```bash
git clone https://github.com/songjuhye/hycu-sap-news-scraper.git
cd hycu-sap-news-scraper
```

### 3단계. 가상환경 만들고 켜기

```bash
python -m venv .venv
```

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (명령 프롬프트)
.venv\Scripts\activate.bat
# macOS / Linux
source .venv/bin/activate
```

프롬프트 앞에 `(.venv)`가 보이면 성공입니다. (PowerShell에서 실행 정책 오류가 나면 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`를 한 번 실행하세요.)

### 4단계. 패키지 설치

```bash
pip install -r requirements.txt
```

### 5단계. 샘플 데이터로 바로 테스트 (계정·네트워크 불필요)

```bash
python -m news_scraper run --sample --dry-run
```

- `output/email_preview.html`을 브라우저로 열면 위 그림과 같은 메일을 볼 수 있습니다.
- 같은 명령을 한 번 더 실행하면 "관심 주제에 해당하는 새 기사가 없어 메일을 보내지 않습니다"가 출력됩니다. (중복 제거 확인)
- 처음부터 다시 하려면 `data/news_scraper.db`를 지우고 실행하세요.

### 6단계. 단위 테스트 실행

```bash
python -m pytest -v        # 18 passed 가 나오면 정상
```

### 7단계. 실제 사이트 수집 (메일은 파일로 저장)

```bash
python -m news_scraper run --dry-run
```

news.sap.com에서 최신 기사를 가져오고, 새 기사 제목을 한국어로 번역해서 `output/`에 메일 파일을 만듭니다.

### 8단계. 이메일 발송 설정 (.env)

1. `.env.example`을 복사해 `.env` 파일을 만듭니다.
   ```bash
   # Windows
   copy .env.example .env
   # macOS / Linux
   cp .env.example .env
   ```
2. Gmail을 쓴다면 Google 계정에서 **2단계 인증**을 켠 뒤 [앱 비밀번호](https://myaccount.google.com/apppasswords)를 만들어 16자리 비밀번호를 복사합니다.
3. `.env`를 메모장 등으로 열어 값을 채웁니다.
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=내계정@gmail.com
   SMTP_PASSWORD=앱비밀번호16자리
   EMAIL_FROM=내계정@gmail.com
   EMAIL_TO=받을주소@example.com
   ```
   `.env`는 `.gitignore`에 들어 있어서 GitHub에 올라가지 않습니다. `.env`가 비어 있으면 자동으로 dry-run으로 동작합니다.

### 9단계. 실제 메일 받기

```bash
python -m news_scraper run --always-email   # 새 기사가 없어도 리포트 메일 1통 발송 (처음 확인용)
python -m news_scraper run                  # 평소: 새 기사나 급증이 있을 때만 발송
```

### 10단계. 주기적으로 실행

- **방법 A. 내장 스케줄러** (창을 켜 둔 동안 60분마다 실행, `Ctrl+C`로 종료)
  ```bash
  python -m news_scraper schedule --interval 60
  ```
- **방법 B. Windows 작업 스케줄러**: 작업 만들기 → 트리거 "매일, 1시간마다 반복" → 동작 "프로그램 시작"
  - 프로그램: `C:\경로\news-scraper\.venv\Scripts\python.exe`
  - 인수: `-m news_scraper run`
  - 시작 위치: `C:\경로\news-scraper`
- **방법 C. macOS / Linux cron** (`crontab -e`)
  ```cron
  0 * * * * cd /path/to/news-scraper && .venv/bin/python -m news_scraper run >> logs/cron.log 2>&1
  ```

### 명령 옵션 정리

| 옵션 | 설명 |
|---|---|
| `--sample` | `sample_data/sap_news_feed_sample.xml` 사용 |
| `--dry-run` | 메일을 보내지 않고 `output/`에 저장 |
| `--always-email` | 새 기사가 없어도 리포트 메일 작성 |
| `--no-translate` | 제목 번역 끄기 (원문 표시) |
| `--config PATH` | 다른 설정 파일 사용 |
| `--interval N` | (schedule) 실행 간격(분) |
| `--max-runs N` | (schedule) N회 실행 후 종료 |

### 관심 주제·키워드 바꾸기

`config/settings.json`의 `topics`에서 주제를 추가하거나 키워드(`patterns`)를 수정합니다. 각 주제는 `label`(메일 표시 이름), `question`(메일에 보이는 질문), `color`(그래프 색), `fields`(검사 범위), `patterns`(정규식), `categories`(RSS 카테고리)로 구성됩니다.

## 6. 샘플 데이터

| 파일 | 내용 |
|---|---|
| `sample_data/sap_news_feed_sample.xml` | 테스트용 RSS 14건. 2026-11-25에 확인한 SAP News 헤드라인과 링크로 만들었습니다. 작성자, 요약문, 본문은 짧게 줄인 테스트용 데이터이며, 인용된 수치(예: 49ers 처리 시간 32% 단축)는 원문 기사에 나온 내용입니다. |
| `sample_data/translations_ko.json` | 샘플 기사 제목의 한국어 번역 (오프라인 테스트용 번역 캐시) |
| `sample_data/sample_articles.json` | 수집 결과(파싱된 기사 목록) |
| `sample_data/sample_result.json` | 분석 결과(주제별 신규 기사, 번역 제목, AI 단계, 성과 문장, 주간 동향) |
| `sample_data/sample_run.log` | 샘플 모드 2회 실행 로그 |
| `sample_data/sample_email.eml`, `email_preview.html`, `trend_chart.png` | dry-run으로 만든 알림 메일 |

## 7. 실행 결과

| 실행 로그 | 단위 테스트 |
|---|---|
| ![터미널](docs/images/terminal_run.png) | ![pytest](docs/images/pytest_result.png) |

![주제별 트렌드 차트](docs/images/trend_chart.png)

샘플 기준 결과 (2026-11-24 기준 최근 7일):

| 관심 주제 | 최근 7일 | 이전 7일 | 판정 |
|---|---|---|---|
| 기업 활용 사례 | 3건 | 0건 | 급증 |
| AI·업무 자동화 | 6건 | 2건 | +200%, 급증 |
| 성과·효과 | 1건 | 0건 | - (49ers: 송장·경비 처리 시간 32% 단축) |

## 8. LLM 활용: 핵심 프롬프트

개발은 Claude(LLM)와 대화하며 진행했습니다. 사용한 핵심 프롬프트는 다음과 같습니다.

1. **요구사항 정의**
   > `https://news.sap.com/` 의 최신 글을 주기적으로 수집하는 크롤러를 만들고, 키워드별 동향을 분석해 이메일로 알려줘. 다른 사람이 계정 없이도 바로 테스트할 수 있게 샘플 데이터와 dry-run 모드를 넣어줘.
2. **수집 방식 결정**
   > 이 사이트에 RSS 피드가 있는지 확인하고, 있으면 RSS를 쓰고 실패하면 HTML을 파싱하는 fallback을 만들어줘.
3. **관심 주제 재설계** (1차 버전을 실행해 보고 메일을 받은 뒤)
   > 관심 주제를 기업 활용 사례(customer story, implemented, went live, rollout), AI·업무 자동화(business AI, generative AI, AI agent, Joule, automation), 성과·효과(reduced, time savings, productivity, accuracy, cost savings) 3가지로 바꿔줘. 각 주제별로 기사 제목을 한국어로 번역해서 보여주고, 주간 동향과 그래프도 3가지 주제로 바꿔줘.
4. **오탐 점검**
   > 키워드를 단순 문자열로 검색하면 엉뚱한 기사가 잡히는데, 오탐 없이 매칭하는 방법과 테스트 케이스를 만들어줘.
5. **문서화**
   > README에 개발 환경과 실행 방법을 번호를 매겨 단계별로 정리하고, 발표 자료를 만들어줘.

## 9. 문제 해결 과정 (디버깅 기록)

| 문제 | 원인 | 해결 |
|---|---|---|
| "AI" 키워드가 엉뚱한 기사에 매칭될 위험 | `"ai" in text` 방식은 said, maintain, email 속 "ai"까지 잡음 | 단어 경계 정규식 `\bAI\b` + 대소문자 구분, 오탐 케이스를 pytest로 고정 |
| 개발자 역할에 관한 기사가 "기업 활용 사례"로 분류됨 | 요약문의 "implementation step"이 `implement(ation)` 패턴에 걸림 | 키워드를 `implemented`, `implements`로 좁히고 회귀 테스트 추가 |
| AI·업무 자동화가 거의 모든 기사에 매칭될 위험 | SAP 기사 본문에는 주제와 상관없이 AI가 자주 등장 | 주제마다 검사 범위(`fields`)를 분리: AI는 제목·요약·카테고리만, 성과는 본문까지 |
| "19% 감소" 같은 업계 통계까지 성과로 잡힐 위험 | 숫자(%)만으로 성과를 판단하면 도입 효과와 무관한 통계도 포함 | 성과 키워드(reduced, savings 등)가 있을 때만 성과로 분류하고, 숫자는 인용 문장 우선순위에만 사용 |
| 개발 환경에서 news.sap.com, 번역 서버 접속 차단(프록시 403) | 개발용 클라우드 샌드박스의 외부 접속 제한 | 샘플 RSS와 번역 캐시를 저장소에 포함하고 `--sample` 모드 추가, 번역 실패 시 원문 제목 유지 |
| 두 번째 실행에서도 같은 "급증" 메일이 또 발송됨 | 새 기사가 없어도 급증 조건이 계속 참이라 매번 알림 | SQLite `alerts` 테이블에 `spike:주제:날짜`를 기록해 하루 한 번만 알림 |
| 샘플 모드에서 트렌드가 모두 0건 | 기준 시각을 "지금"으로 잡으면 과거 샘플 기사가 7일 창 밖으로 벗어남 | 샘플 모드는 가장 최근 기사 시각을 기준(as_of)으로 사용 |
| 그래프·메일에서 한글이 깨짐 | matplotlib 기본 폰트에 한글이 없음 | 맑은 고딕 → Apple 고딕 → 나눔고딕 → Noto CJK 순서로 설치된 한글 폰트를 자동 선택 |
| 1차 버전 DB와 2차 버전 DB 구조가 다름 | 키워드 열이 주제·번역 제목 열로 바뀜 | DB 파일명을 `data/news_scraper.db`로 바꿔 기존 파일과 충돌하지 않게 함 |
