from homeassistant.util import slugify

DOMAIN = "custom_calendar"
CONF_CAL_ID = "cal_id"
CONF_SEARCH = "search"
CONF_OFFSET = "offset"
CONF_DAYS = "days"
CONF_UNIQUE_ID = "unique_id"

DEFAULT_DAYS = 30
DEFAULT_OFFSET = "!!"  # 일정 제목에서 미리 알림 분을 찾는 표시 (예: "회의 !!30")
MAX_DAYS = 365
TODO_EVENT_DURATION_MINUTES = 30  # 마감 '시각'이 있는 할일 항목을 캘린더 이벤트로 만들 때의 길이

# custom_calendar.refresh 서비스가 보내고 모든 엔티티가 듣는 갱신 신호.
# 보내는 쪽(__init__.py)과 듣는 쪽(calendar.py)이 이 정의 하나를 함께 쓴다.
SIGNAL_REFRESH = f"{DOMAIN}_refresh"


def as_cal_id_list(value):
    """cal_id 값을 항상 리스트로 반환.

    기존 버전(1.0.x)에서는 cal_id가 단일 문자열로 저장되어 있었고,
    이번 버전부터는 여러 개를 선택할 수 있어 리스트로 저장된다.
    두 형태 모두 안전하게 처리하기 위한 호환 헬퍼.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def entity_id_for_unique_id(unique_id) -> str:
    """고유 ID로 만들어질 엔티티 ID. 달력 엔티티와 설정 화면의 중복 검사가 같이 쓴다."""
    return f"calendar.{slugify(unique_id)}"
