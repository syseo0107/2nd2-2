"""실제 API 대신 가짜 응답으로 전체 흐름을 확인한다."""

import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import travel_planner  # noqa: E402

DATE = "2027-03-15"
KEYS = {"OPENAI_API_KEY": "test-llm-secret", "KAKAO_REST_API_KEY": "test-kakao-secret"}
REPORT = "\n".join(f"## {h}\n{h} 내용\n" for h in travel_planner.LLM_HEADINGS) + "\n## 맛집 추천\n- 지어낸 식당\n"


def city(name="강릉"):
    return {"recommended_city": name, "weather": "포근함", "events": ["봄 축제"], "reason": "바다가 좋다. 한산하다."}


def place(name="초당집"):
    return {"place_name": name, "road_address_name": "강원 강릉시 1", "address_name": "", "category_name": "음식점 > 한식",
            "place_url": "http://place.map.kakao.com/1", "x": "128.9", "y": "37.7"}


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        if self.data is None:
            raise ValueError
        return self.data


@pytest.fixture
def api(monkeypatch, tmp_path):
    """llm과 kakao 목록에 넣은 응답을 차례로 돌려주고, 보낸 요청을 calls에 남긴다."""
    class Api:
        llm, kakao, calls = [], [], []
    fake = Api()
    fake.llm, fake.kakao, fake.calls = [], [], []

    def request(method, url, **kwargs):
        fake.calls.append((method, url, kwargs))
        reply = (fake.kakao if "kakao" in url else fake.llm).pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            reply = Reply({"choices": [{"message": {"content": reply}}]})
        return reply

    monkeypatch.setattr(requests, "request", request)
    monkeypatch.setattr(travel_planner, "ROOT", tmp_path)
    monkeypatch.setattr(travel_planner, "RESULTS", tmp_path / "results")
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)
    return fake


def run(*extra):
    travel_planner.main(["--date", DATE, *extra])
    raw = json.loads((travel_planner.RESULTS / f"{DATE}_raw.json").read_text(encoding="utf-8"))
    return raw, (travel_planner.RESULTS / f"{DATE}_travel_plan.md").read_text(encoding="utf-8")


def test_normal_run(api, capsys):
    api.llm = ["```json\n" + json.dumps(city()) + "\n```", REPORT]
    api.kakao = [Reply({"documents": [place()]})]
    raw, report = run()
    assert raw["recommendation"] == city()
    assert raw["restaurants"][0]["lat"] == 37.7 and raw["restaurants"][0]["lng"] == 128.9
    assert raw["errors"] == []
    assert [line[3:] for line in report.splitlines() if line.startswith("## ")] == [
        "추천 지역", "추천 이유", "날씨 요약", "행사/축제", "맛집 추천", "1일 일정 제안", "오류 요약(errors)"]
    assert "초당집" in report and "지어낸 식당" not in report
    method, _, kakao = api.calls[1]
    assert method == "GET" and kakao["params"]["query"] == "강릉 맛집"
    everything = capsys.readouterr().out + report + json.dumps(raw)
    assert not any(key in everything for key in KEYS.values())


@pytest.mark.parametrize("bad", ["2027/03/15", "2027-3-5", "2027-02-30", "내일"])
@pytest.mark.parametrize("option", ["-date", "--date"])
def test_bad_date_prints_usage(api, capsys, option, bad):
    with pytest.raises(SystemExit) as stop:
        travel_planner.main([option, bad])
    assert stop.value.code == 2 and "usage:" in capsys.readouterr().err
    assert api.calls == []


@pytest.mark.parametrize("name", KEYS)
def test_missing_key_stops(api, monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(SystemExit) as stop:
        run()
    assert name in stop.value.code and ".env" in stop.value.code and api.calls == []


@pytest.mark.parametrize("reply, type_, text", [
    (Reply({"documents": []}), "EMPTY_RESULT", "장소 검색 결과 0건"),
    (Reply({}, 401), "AUTH_ERROR", "장소 검색 실패"),
    (Reply({}, 429), "QUOTA_ERROR", "장소 검색 실패"),
    (Reply(None), "PARSE_ERROR", "장소 검색 실패"),
    (requests.ConnectionError("x"), "NETWORK_ERROR", "장소 검색 실패"),
])
def test_place_failure_still_reports(api, reply, type_, text):
    api.llm, api.kakao = [json.dumps(city()), REPORT], [reply]
    raw, report = run()
    assert raw["restaurants"] == [] and raw["errors"][0]["type"] == type_
    assert f"데이터 없음 ({text})" in report and type_ in report


def test_bad_json_retried_once(api):
    api.llm, api.kakao = ["강릉 추천!", json.dumps(city()), REPORT], [Reply({"documents": [place()]})]
    assert run()[0]["recommendation"] == city()

    api.llm, api.calls = ['{"recommended_city": "강릉"}', "또 실패", "쓰이면 안 됨"], []
    with pytest.raises(SystemExit):
        run("--refresh")
    assert len(api.calls) == 2


@pytest.mark.parametrize("reply", [Reply({}, 500), "제목이 없는 글"])
def test_report_failure_uses_data_then_recovers(api, reply):
    api.llm, api.kakao = [json.dumps(city()), reply], [Reply({"documents": [place()]})]
    raw, report = run()
    assert raw["errors"][0]["step"] == "report" and "바다가 좋다" in report and "초당집" in report
    api.llm, api.calls = [REPORT], []
    assert run()[0]["errors"] == [] and len(api.calls) == 1


def test_cache(api):
    api.llm, api.kakao = [json.dumps(city()), REPORT], [Reply({}, 401)]
    run()
    api.llm, api.kakao, api.calls = [REPORT], [Reply({"documents": [place()]})], []
    raw, report = run()  # 실패했던 맛집 검색과 리포트만 다시 한다.
    assert len(api.calls) == 2 and raw["errors"] == [] and "초당집" in report
    api.calls = []
    run()
    assert api.calls == []
    api.llm, api.kakao = [json.dumps(city("제주")), REPORT], [Reply({"documents": []})]
    assert run("--refresh")[0]["recommendation"]["recommended_city"] == "제주"


def test_multiple_cities(api):
    api.llm = [json.dumps({"recommended_cities": [city("강릉"), city("제주")]}), REPORT]
    api.kakao = [Reply({"documents": [place()]}), Reply({}, 403)]
    raw, report = run("--cities", "2")
    assert [c["recommended_city"] for c in raw["recommendation"]["recommended_cities"]] == ["강릉", "제주"]
    food = report.split("## 맛집 추천")[1].split("\n## ")[0]
    assert food.index("### 강릉") < food.index("초당집") < food.index("### 제주") < food.index("데이터 없음")
