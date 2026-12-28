"""Custom Calendar가 만든 달력은 원본으로 쓰지 않는다.

Custom Calendar끼리 원본으로 이으면 조회가 자기 자신으로 끝없이 되돌아올 수 있다.
설정 화면(config_flow.py)과 엔티티(calendar.py)가 같은 기준으로 판단한다.
엔티티 ID를 바꿔도 잡히도록 엔티티 레지스트리의 통합(platform)으로 구분한다.
"""
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN


def is_custom_calendar(hass: HomeAssistant, entity_id: str) -> bool:
    """entity_id가 Custom Calendar가 만든 달력인지."""
    entry = er.async_get(hass).async_get(entity_id)
    return entry is not None and entry.platform == DOMAIN


def custom_calendar_entity_ids(hass: HomeAssistant) -> list[str]:
    """Custom Calendar가 만든 모든 달력의 현재 엔티티 ID."""
    return sorted(
        entry.entity_id for entry in er.async_get(hass).entities.values() if entry.platform == DOMAIN
    )
