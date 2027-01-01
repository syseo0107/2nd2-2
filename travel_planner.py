"""국내 여행지 추천 프로그램.

python travel_planner.py --date "2027-03-15"
LLM 추천 -> 맛집 검색 -> LLM 리포트 작성 순서로 실행하고 results/에 저장한다.
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from planner.api import ApiError
from planner.llm import LLM, check_cities
from planner.places import make_query, search_restaurants
from planner.report import LLM_HEADINGS, build_report, missing_headings, split_sections

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
DEFAULT_BASE_URL = "https://copa.codyssey.kr/v1"
DEFAULT_MODEL = "gpt-5.4-mini"

KEY_GUIDE = """API 키가 없습니다: {names}

설정 방법 (둘 중 하나)
  1. .env.example을 .env로 복사하고 키를 적습니다.
  2. 환경변수로 넣습니다.
     macOS/Linux:        export {first}="YOUR_KEY"
     Windows PowerShell: $env:{first}="YOUR_KEY"
키는 코드나 README에 적지 말고, .env는 GitHub에 올리지 마세요."""


def travel_date(text: str) -> str:
    try:
        if datetime.strptime(text, "%Y-%m-%d").strftime("%Y-%m-%d") == text:
            return text
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(f"날짜는 YYYY-MM-DD 형식의 실제 날짜여야 합니다: {text}")


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="날짜에 맞는 국내 여행지를 추천하고 리포트를 만듭니다.")
    parser.add_argument("-date", "--date", required=True, type=travel_date, metavar="YYYY-MM-DD", help="여행 날짜 (필수)")
    parser.add_argument("--cities", type=int, choices=(1, 2, 3), default=1, help="추천받을 지역 수 (기본 1)")
    parser.add_argument("--refresh", action="store_true", help="저장된 결과를 쓰지 않고 처음부터 다시 실행")
    return parser.parse_args(argv)


def read_keys() -> tuple[str, str]:
    """환경변수나 .env에서 키를 읽는다. 하나라도 없으면 안내하고 끝낸다."""
    load_dotenv(ROOT / ".env")
    names = ("OPENAI_API_KEY", "KAKAO_REST_API_KEY")
    keys = [os.environ.get(name, "").strip() for name in names]
    missing = [name for name, key in zip(names, keys) if not key or not key.isascii()]
    if missing:
        sys.exit(KEY_GUIDE.format(names=", ".join(missing), first=missing[0]))
    return keys[0], keys[1]


def load_cache(path: Path, date: str, count: int) -> dict | None:
    """같은 날짜, 같은 지역 수로 저장한 원본 JSON을 읽는다. 쓸 수 없는 파일이면 None."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        recommendation = raw["recommendation"]
        check_cities(recommendation.get("recommended_cities", [recommendation]), count)
        ok = raw["date"] == date and isinstance(raw["restaurants"], list) and isinstance(raw["errors"], list)
        return raw if ok else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def save(path: Path, text: str) -> None:
    """임시 파일에 다 쓴 뒤 바꿔 넣어, 중간에 꺼져도 반쯤 쓴 파일이 남지 않게 한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def find_restaurants(kakao_key: str, names: list[str], errors: list[dict]) -> list[dict]:
    """지역마다 맛집을 찾는다. 실패해도 오류만 기록하고 계속한다."""
    found = []
    for name in names:
        try:
            items = search_restaurants(kakao_key, name)
        except ApiError as exc:
            print(f" - {name} 오류: {exc.hint}")
            print(" - 맛집 섹션은 '데이터 없음'으로 처리하고 계속 진행합니다.")
            errors.append({"step": "place_search", "type": exc.type, "message": exc.message, "city": name})
            continue
        if items:
            print(f" - {name} 맛집 {len(items)}곳 검색 완료")
        else:
            print(f" - {name} 검색 결과 0건. 다음 단계로 진행합니다.")
            errors.append({"step": "place_search", "type": "EMPTY_RESULT",
                           "message": f"0 results for query={make_query(name)}", "city": name})
        found += items
    return found


def run(date: str, count: int, refresh: bool, llm: LLM, kakao_key: str) -> Path:
    raw_path = RESULTS / f"{date}_raw.json"
    report_path = RESULTS / f"{date}_travel_plan.md"
    raw = None if refresh else load_cache(raw_path, date, count)

    print("[1/3] 1차 추천 생성 중(LLM)...")
    if raw:
        print(f" - 저장된 결과 사용: {raw_path.relative_to(ROOT)}")
        recommendation, restaurants, errors = raw["recommendation"], raw["restaurants"], raw["errors"]
    else:
        cities = llm.recommend(date, count, lambda why: print(f" - JSON 해석 실패({why}). 한 번 다시 요청합니다."))
        recommendation = cities[0] if count == 1 else {"recommended_cities": cities}
        restaurants, errors = [], []
    cities = recommendation.get("recommended_cities", [recommendation])
    names = [c["recommended_city"] for c in cities]
    for name in names:
        print(f' - recommended_city: "{name}"')

    print("[2/3] 맛집 검색 중(지도/장소 API)...")
    if raw:
        # 지난번에 키나 네트워크 문제로 실패한 지역만 다시 찾는다.
        todo = [e["city"] for e in errors if e["step"] == "place_search" and e["type"] != "EMPTY_RESULT"]
        errors = [e for e in errors if e.get("city") not in todo]
    else:
        todo = names
    if todo:
        restaurants = restaurants + find_restaurants(kakao_key, todo, errors)
    else:
        print(f" - 저장된 맛집 {len(restaurants)}곳 사용")

    print("[3/3] 최종 리포트 생성 중(LLM)...")
    report_failed = any(e["step"] == "report" for e in errors)
    if raw and not todo and not report_failed and report_path.exists():
        print(" - 저장된 리포트 사용")
        return report_path

    errors = [e for e in errors if e["step"] != "report"]
    sections = {}
    try:
        sections = split_sections(llm.write_report(date, cities, restaurants, LLM_HEADINGS))
        if missing := missing_headings(sections):
            raise ApiError("PARSE_ERROR", f"missing sections: {', '.join(missing)}", "리포트에 빠진 항목이 있습니다.")
        print(" - 리포트 생성 완료")
    except ApiError as exc:
        print(f" - 오류: {exc.hint} 빠진 부분은 원본 데이터로 채웁니다.")
        errors.append({"step": "report", "type": exc.type, "message": exc.message})

    save(raw_path, json.dumps({
        "date": date,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "recommendation": recommendation,
        "restaurants": restaurants,
        "errors": errors,
    }, ensure_ascii=False, indent=2) + "\n")
    save(report_path, build_report(date, cities, restaurants, errors, sections))
    return report_path


def main(argv=None) -> None:
    args = parse_args(argv)
    openai_key, kakao_key = read_keys()
    llm = LLM(openai_key,
              os.environ.get("OPENAI_BASE_URL", "").strip() or DEFAULT_BASE_URL,
              os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_MODEL)
    try:
        report = run(args.date, args.cities, args.refresh, llm, kakao_key)
    except ApiError as exc:
        sys.exit(f" - 오류: {exc.hint} ({exc.type}: {exc.message})\n1차 추천을 받지 못해 종료합니다.")
    except OSError as exc:
        sys.exit(f"결과를 저장하지 못했습니다: {exc}")
    print(f"완료! {report.relative_to(ROOT)} 를 확인하세요.")
    print(f"원본 데이터: {report.parent.relative_to(ROOT)}/{args.date}_raw.json")


if __name__ == "__main__":
    main()
