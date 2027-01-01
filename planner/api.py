"""두 API가 함께 쓰는 HTTP 요청과 오류 분류."""

import requests


class ApiError(Exception):
    """API 호출이나 응답 해석이 실패했을 때. type은 원본 JSON의 errors에 그대로 남는다."""

    def __init__(self, type_: str, message: str, hint: str = ""):
        super().__init__(message)
        self.type = type_
        self.message = message
        self.hint = hint


def request_json(method: str, url: str, *, headers: dict, timeout: int, **kwargs) -> dict:
    """요청을 보내고 JSON 객체를 돌려준다.

    응답 본문이나 헤더는 오류 메시지에 넣지 않는다. 키가 로그와 결과 파일에 남는 것을 막기 위해서다.
    """
    try:
        response = requests.request(method, url, headers=headers, timeout=timeout, **kwargs)
    except requests.RequestException as exc:
        raise ApiError("NETWORK_ERROR", type(exc).__name__, "연결 실패. 인터넷 연결을 확인하세요.") from None

    status = response.status_code
    if status in (401, 403):
        raise ApiError("AUTH_ERROR", f"HTTP {status}", f"인증 실패({status}). 키 설정을 확인하세요.")
    if status in (402, 429):
        raise ApiError("QUOTA_ERROR", f"HTTP {status}", f"사용 한도 초과({status}). 잠시 뒤 다시 실행하세요.")
    if status != 200:
        raise ApiError("HTTP_ERROR", f"HTTP {status}", f"요청 실패({status}). API 주소와 설정을 확인하세요.")

    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ApiError("PARSE_ERROR", "response is not a JSON object", "응답이 JSON 형식이 아닙니다.")
    return data
