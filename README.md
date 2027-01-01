# 국내 여행지 추천 프로그램

여행 날짜를 넣으면 LLM이 그 시기에 좋은 지역을 추천하고, 카카오 장소 검색으로 맛집을 찾아 여행 리포트를 만드는 CLI 프로그램입니다.

```mermaid
flowchart LR
  A["날짜 입력"] --> B["1. LLM 추천<br>JSON"]
  B -->|recommended_city| C["2. 카카오 맛집 검색"]
  B --> D["3. LLM 리포트 작성"]
  C --> D
  D --> E["results/<br>JSON, Markdown"]
```

| 역할 | 사용한 API |
|---|---|
| LLM | OpenAI 방식 API (기본 주소는 Codyssey API, 기본 모델은 `gpt-5.4-mini`) |
| 장소 검색 | Kakao Local, 키워드로 장소 검색 |

미션 내용과 실행 과정을 그림으로 보려면 [미션 설명 웹페이지](https://2nd2-2.uxdbea.com/)를 엽니다. 페이지의 원본은 `web/`에 있고, `main`에 올리면 Cloudflare가 자동으로 배포합니다.

## 설치

Python 3.10 이상이 필요합니다.

```bash
git clone https://github.com/syseo0107/2nd2-2
cd 2nd2-2
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## API 키 설정

키 두 개가 필요합니다. 하나라도 없으면 프로그램이 설정 방법을 안내하고 바로 끝납니다.

| 이름 | 받는 곳 |
|---|---|
| `OPENAI_API_KEY` | Codyssey API의 OpenAI 방식 키 |
| `KAKAO_REST_API_KEY` | [Kakao Developers](https://developers.kakao.com) 앱의 REST API 키. 앱 관리 페이지의 [카카오맵] > [사용 설정]이 ON이어야 합니다. 무료 쿼터는 계정에서 처음 켠 앱에만 있으므로, 이미 켠 앱이 있으면 그 앱의 키를 씁니다. |

**방법 1. `.env` 파일**

```bash
cp .env.example .env             # 그다음 .env를 열어 값을 적습니다.
```

**방법 2. 환경변수** (현재 터미널에만 적용)

```bash
export OPENAI_API_KEY="YOUR_KEY"           # macOS/Linux
export KAKAO_REST_API_KEY="YOUR_KEY"
```

```powershell
$env:OPENAI_API_KEY="YOUR_KEY"             # Windows PowerShell
$env:KAKAO_REST_API_KEY="YOUR_KEY"
```

OpenAI에서 직접 받은 키를 쓰려면 `OPENAI_BASE_URL`을 `https://api.openai.com/v1`로, `OPENAI_MODEL`을 그 키로 쓸 수 있는 모델로 바꿉니다.

### 키가 새지 않게 하려면

- 키는 `.env`나 환경변수에만 둡니다. 코드, README, 결과 파일, 화면 캡처에 넣지 않습니다.
- `.env`는 `.gitignore`에 있어 GitHub에 올라가지 않습니다. `.env.example`에는 실제 키를 적지 않습니다.
- 프로그램은 오류가 나도 키와 API 응답 본문을 출력하거나 저장하지 않습니다.
- 키가 한 번이라도 공개됐다면 파일을 지우는 것으로는 부족합니다. 발급처에서 폐기하고 새로 받습니다.

## 실행

```bash
python travel_planner.py --date "2027-03-15"
```

| 옵션 | 뜻 |
|---|---|
| `--date YYYY-MM-DD` | 여행 날짜 (필수). `-date`로 써도 됩니다. |
| `--cities 2` | 추천받을 지역 수, 1~3 (기본 1) |
| `--refresh` | 저장된 결과를 쓰지 않고 처음부터 다시 실행 |

날짜 형식이 다르거나 없는 날짜면 사용법을 출력하고 끝납니다.

## 결과 확인

`results/` 폴더에 입력한 여행 날짜로 파일 두 개가 생깁니다. 같은 날짜로 지역 수를 바꾸거나 `--refresh`를 쓰면 덮어씁니다.

| 파일 | 내용 |
|---|---|
| `2027-03-15_travel_plan.md` | 최종 여행 리포트 |
| `2027-03-15_raw.json` | 원본 데이터 |

저장소에는 실제 API로 실행한 예시 두 개가 들어 있습니다. 이 날짜로 처음부터 실행해 보려면 `--refresh`를 붙입니다.

- [2027-03-15, 지역 1곳](results/2027-03-15_travel_plan.md)
- [2027-10-09, 지역 2곳](results/2027-10-09_travel_plan.md)

원본 JSON의 구조입니다.

| 키 | 내용 |
|---|---|
| `recommendation` | 1차 추천. `recommended_city`, `weather`, `events`, `reason`. 지역이 여러 곳이면 `recommended_cities` 배열 안에 같은 구조로 들어갑니다. |
| `restaurants` | 지역마다 최대 5곳. `city`, `name`, `address`, `category`, `url`, `lat`, `lng` |
| `errors` | 오류 목록. `step`, `type`, `message`, 장소 검색 오류에는 `city`. 없으면 빈 배열 |

리포트의 글은 LLM이 쓰고, 맛집 목록과 오류 요약은 코드가 원본 데이터로 채웁니다. LLM이 없는 식당을 지어내도 맛집 목록에 들어가지 않습니다. 날씨와 행사는 LLM이 아는 일반적인 정보이므로 실제 예보와 일정은 따로 확인해야 합니다.

## 오류가 났을 때

| 상황 | 동작 |
|---|---|
| API 키 없음 | 설정 방법을 안내하고 즉시 종료 |
| 1차 추천의 JSON이 잘못됨 | 필수 키만 다시 달라고 한 번 재요청. 또 실패하면 종료 |
| 1차 추천 API 호출 실패 | 이유를 출력하고 종료 |
| 맛집 검색 실패 또는 0건 | 맛집을 "데이터 없음"으로 적고 리포트까지 진행 |
| 리포트 작성 실패 | 원본 데이터로 리포트를 채워 저장 |

`errors`의 `type`은 `AUTH_ERROR`(401, 403), `QUOTA_ERROR`(402, 429), `NETWORK_ERROR`, `HTTP_ERROR`, `PARSE_ERROR`, `EMPTY_RESULT` 중 하나입니다.

## 보너스 과제

- **복수 지역 추천**: `--cities 2` 또는 `3`을 쓰면 지역마다 맛집을 찾고 리포트를 지역별로 나눕니다.
- **결과 캐싱**: 같은 날짜와 지역 수로 다시 실행하면 API를 부르지 않고 저장된 결과를 씁니다. 지난번에 실패한 맛집 검색이 있으면 그 지역만 다시 찾고 리포트를 새로 씁니다. 리포트 파일만 지우면 리포트만 다시 만듭니다.

## 파일 구성

| 파일 | 역할 |
|---|---|
| `travel_planner.py` | CLI, 키 확인, 전체 흐름, 저장과 캐싱 |
| `planner/api.py` | 두 API가 함께 쓰는 요청과 오류 분류 |
| `planner/llm.py` | 프롬프트, 1차 추천 JSON 검사, 리포트 요청 |
| `planner/places.py` | 카카오 맛집 검색 |
| `planner/report.py` | Markdown 리포트 조립 |
| `web/` | 미션 설명 웹페이지. 프로그램 실행에는 쓰이지 않습니다. |
| `docs/개념정리.md` | 과제 목표 네 가지를 이 코드로 설명한 문서 |

테스트는 가짜 API 응답을 쓰므로 키 없이 돌아갑니다.

```bash
pip install -r requirements-dev.txt
pytest
```
