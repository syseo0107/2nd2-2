"""Kakao Local API 연동. 키워드로 장소 검색을 GET으로 부른다."""

from .api import request_json

URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
RESTAURANT = "FD6"  # 카카오 카테고리 코드: 음식점
TIMEOUT = 10


def make_query(city: str) -> str:
    return f"{city} 맛집"


def search_restaurants(api_key: str, city: str, size: int = 5) -> list[dict]:
    data = request_json(
        "GET", URL, timeout=TIMEOUT,
        headers={"Authorization": f"KakaoAK {api_key}"},
        params={"query": make_query(city), "category_group_code": RESTAURANT, "size": size},
    )
    documents = data.get("documents")
    if not isinstance(documents, list):
        documents = []
    return [to_restaurant(city, d) for d in documents if isinstance(d, dict) and d.get("place_name")]


def to_restaurant(city: str, doc: dict) -> dict:
    """카카오 응답에서 쓸 값만 고른다. 카카오의 x는 경도, y는 위도다."""
    return {
        "city": city,
        "name": doc["place_name"],
        "address": doc.get("road_address_name") or doc.get("address_name") or "",
        "category": doc.get("category_name") or "",
        "url": doc.get("place_url") or "",
        "lat": to_number(doc.get("y")),
        "lng": to_number(doc.get("x")),
    }


def to_number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
