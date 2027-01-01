"""최종 리포트 조립.

글은 LLM이 쓰고, 맛집 목록과 오류 요약은 코드가 원본 데이터로 채운다.
LLM이 없는 식당을 지어내거나 오류를 빠뜨려도 리포트에 남지 않게 하기 위해서다.
"""

import re

CITY, REASON, WEATHER, EVENTS = "추천 지역", "추천 이유", "날씨 요약", "행사/축제"
FOOD, PLAN, ERRORS = "맛집 추천", "1일 일정 제안", "오류 요약(errors)"
LLM_HEADINGS = [CITY, REASON, WEATHER, EVENTS, PLAN]
ORDER = [CITY, REASON, WEATHER, EVENTS, FOOD, PLAN, ERRORS]


def split_sections(markdown: str) -> dict[str, str]:
    """LLM이 쓴 Markdown을 '## 제목' 기준으로 나눈다."""
    parts = re.split(r"^##[ \t]+(.+?)[ \t]*$", markdown, flags=re.MULTILINE)
    return {title: body.strip() for title, body in zip(parts[1::2], parts[2::2]) if body.strip()}


def missing_headings(sections: dict[str, str]) -> list[str]:
    return [h for h in LLM_HEADINGS if h not in sections]


def build_report(date: str, cities: list[dict], restaurants: list[dict], errors: list[dict],
                 written: dict[str, str]) -> str:
    sections = data_sections(cities, restaurants, errors)
    sections.update({h: written[h] for h in LLM_HEADINGS if h in written})
    body = "\n\n".join(f"## {h}\n\n{sections[h]}" for h in ORDER)
    note = "> 날씨와 행사는 LLM이 그 시기의 일반적인 정보로 쓴 것입니다. 떠나기 전에 실제 예보와 행사 일정을 확인하세요."
    return f"# {date} 국내 여행 추천 리포트\n\n{note}\n\n{body}\n"


def data_sections(cities: list[dict], restaurants: list[dict], errors: list[dict]) -> dict[str, str]:
    """원본 데이터만으로 만든 섹션. LLM이 빠뜨린 부분도 이 값으로 채운다."""
    def by_city(render) -> str:
        if len(cities) == 1:
            return render(cities[0])
        return "\n\n".join(f"### {c['recommended_city']}\n\n{render(c)}" for c in cities)

    def food(city: dict) -> str:
        name = city["recommended_city"]
        found = [r for r in restaurants if r["city"] == name]
        return "\n".join(food_line(r) for r in found) or f"- 데이터 없음 ({no_data_reason(name, errors)})"

    return {
        CITY: "\n".join(f"- {c['recommended_city']}" for c in cities),
        REASON: by_city(lambda c: c["reason"]),
        WEATHER: by_city(lambda c: c["weather"]),
        EVENTS: by_city(lambda c: "\n".join(f"- {e}" for e in c["events"])),
        FOOD: by_city(food),
        PLAN: "- 데이터 없음 (일정 생성 실패)",
        ERRORS: "\n".join(f"- [{e['step']}] {e['type']}: {e['message']}" for e in errors) or "- 없음",
    }


def no_data_reason(city: str, errors: list[dict]) -> str:
    failed = any(e.get("city") == city and e["type"] != "EMPTY_RESULT" for e in errors)
    return "장소 검색 실패" if failed else "장소 검색 결과 0건"


def food_line(r: dict) -> str:
    name = f"[{r['name']}]({r['url']})" if r["url"] else r["name"]
    details = " / ".join(v for v in (r["category"], r["address"]) if v)
    return f"- {name}" + (f": {details}" if details else "")
