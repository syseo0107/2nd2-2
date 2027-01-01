"""LLM API 연동. OpenAI 방식의 chat/completions를 POST로 부른다."""

import json

from .api import ApiError, request_json

TIMEOUT = 90

RECOMMEND_PROMPT = """너는 국내 여행 기획자다. 사용자가 준 날짜에 여행하기 좋은 대한민국 지역 {count}곳을 추천한다.
설명이나 코드 블록 없이 아래 형식의 JSON만 출력한다.
{schema}
- recommended_city: 지도 검색에 쓸 시/군 이름. 예: "제주", "강릉"{distinct}
- weather: 그 시기의 일반적인 날씨 요약 한 문장. 실시간 예보처럼 쓰지 않는다.
- events: 그 시기의 행사나 축제 후보 1~3개. 날짜가 확실하지 않으면 "(일정 확인 필요)"를 붙인다.
- reason: 추천 근거 2~4문장."""

CITY_SCHEMA = '{"recommended_city": "문자열", "weather": "문자열", "events": ["문자열"], "reason": "문자열"}'

RETRY_PROMPT = "방금 답은 쓸 수 없다. 이유: {problem}\n필수 키만 넣어 다음 형식의 JSON으로 다시 출력한다. 다른 글자는 쓰지 않는다.\n{schema}"

REPORT_PROMPT = """너는 국내 여행 리포트 작성자다. 사용자가 준 JSON 자료만 근거로 한국어 Markdown 리포트를 쓴다.
아래 제목을 이 순서대로, 글자 그대로 쓴다. 제목 앞뒤에 다른 글을 붙이지 않는다.
{headings}
- "추천 지역"은 지역마다 "- 지역 이름: 한 줄 소개" 목록으로 쓴다.
- 나머지 제목은 지역이 여러 곳일 때만 "### 지역 이름"으로 나눈다. 한 곳이면 나누지 않는다.
- "추천 이유"는 자료의 reason을 요약한다. "행사/축제"는 목록으로 쓴다.
- "1일 일정 제안"은 지역마다 오전, 오후, 저녁으로 나누고, 식사는 자료에 있는 맛집 이름만 쓴다. 맛집 자료가 없으면 식당 이름을 지어내지 않는다.
- 여행자가 읽는 글이다. "자료", "JSON" 같은 말을 쓰지 않는다.
- 자료에 없는 가격, 영업시간, 행사 날짜를 지어내지 않는다."""


class LLM:
    def __init__(self, api_key: str, base_url: str, model: str):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.headers = {"Authorization": f"Bearer {api_key}"}

    def _chat(self, messages: list[dict]) -> str:
        data = request_json("POST", self.url, headers=self.headers, timeout=TIMEOUT,
                            json={"model": self.model, "messages": messages})
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            content = None
        if not isinstance(content, str) or not content.strip():
            raise ApiError("PARSE_ERROR", "empty LLM response", "LLM 응답이 비어 있습니다.")
        return content

    def recommend(self, date: str, count: int, on_retry) -> list[dict]:
        """1차 추천을 받는다. JSON이 잘못되면 한 번만 다시 요청한다."""
        schema = CITY_SCHEMA if count == 1 else '{"recommended_cities": [' + CITY_SCHEMA + f", ... 총 {count}개]}}"
        distinct = "" if count == 1 else ". 서로 다른 지역이어야 한다."
        messages = [
            {"role": "system", "content": RECOMMEND_PROMPT.format(count=count, schema=schema, distinct=distinct)},
            {"role": "user", "content": f"여행 날짜: {date}"},
        ]
        answer = self._chat(messages)
        try:
            return parse_recommendation(answer, count)
        except ValueError as problem:
            on_retry(str(problem))
            messages += [
                {"role": "assistant", "content": answer},
                {"role": "user", "content": RETRY_PROMPT.format(problem=problem, schema=schema)},
            ]
        try:
            return parse_recommendation(self._chat(messages), count)
        except ValueError as problem:
            raise ApiError("PARSE_ERROR", str(problem), "LLM이 올바른 JSON을 주지 않았습니다.") from None

    def write_report(self, date: str, cities: list[dict], restaurants: list[dict], headings: list[str]) -> str:
        material = {"date": date, "cities": cities, "restaurants": restaurants}
        return self._chat([
            {"role": "system", "content": REPORT_PROMPT.format(headings="\n".join(f"## {h}" for h in headings))},
            {"role": "user", "content": json.dumps(material, ensure_ascii=False)},
        ])


def parse_recommendation(text: str, count: int) -> list[dict]:
    """LLM 답변을 지역 목록으로 바꾼다. 형식이 다르면 ValueError를 낸다."""
    start, end = text.find("{"), text.rfind("}")  # ```json 울타리나 앞뒤 설명이 붙어도 읽는다.
    try:
        data = json.loads(text[start:end + 1]) if start >= 0 else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise ValueError("JSON 객체가 아님")
    return check_cities([data] if count == 1 else data.get("recommended_cities"), count)


def check_cities(items, count: int) -> list[dict]:
    """필수 키와 타입을 확인하고, 필요한 키만 남긴다."""
    if not isinstance(items, list) or len(items) != count:
        raise ValueError(f"추천 지역이 {count}개가 아님")
    cities = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("추천 지역이 JSON 객체가 아님")
        city = {}
        for key in ("recommended_city", "weather", "reason"):
            value = item.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key}가 비어 있거나 문자열이 아님")
            city[key] = " ".join(value.split())
        events = item.get("events")
        if not isinstance(events, list) or not events or not all(isinstance(e, str) and e.strip() for e in events):
            raise ValueError("events가 문자열 1~3개의 배열이 아님")
        city["events"] = [" ".join(e.split()) for e in events[:3]]
        cities.append(city)
    if len({c["recommended_city"] for c in cities}) != count:
        raise ValueError("같은 지역이 두 번 나옴")
    return cities
