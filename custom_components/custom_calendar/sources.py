"""Custom Calendar가 다른 Custom Calendar를 원본으로 쓸 때의 규칙.

설정 화면(config_flow.py)과 엔티티(calendar.py)가 같은 규칙으로 순환을 판단한다.
"""
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

from .const import CONF_CAL_ID, CONF_UNIQUE_ID, DOMAIN, as_cal_id_list


def entity_id_for_unique_id(unique_id) -> str:
    """고유 ID로 만들어질 엔티티 ID."""
    return f"calendar.{slugify(unique_id)}"


def entity_id_of_entry(hass: HomeAssistant, entry) -> str:
    """설정 항목이 만든 달력 엔티티 ID. 등록 전이면 고유 ID로 만들어질 ID."""
    for reg_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if reg_entry.domain == "calendar":
            return reg_entry.entity_id
    config = {**entry.data, **entry.options}
    return entity_id_for_unique_id(config.get(CONF_UNIQUE_ID, entry.entry_id))


def loop_sources(hass: HomeAssistant, own_entity_id, selected, own_entry_id=None) -> set[str]:
    """selected 중 따라가면 own_entity_id로 돌아오는 원본(직접이든 다른 Custom Calendar를 거쳐서든).

    이런 원본을 조회하면 조회가 끝없이 반복된다. 다른 Custom Calendar의 원본은 저장된 설정으로
    따라가고, 지금 판단하는 항목(own_entry_id)의 저장값은 쓰지 않고 selected를 본다.
    """
    graph = {
        entity_id_of_entry(hass, entry): as_cal_id_list({**entry.data, **entry.options}.get(CONF_CAL_ID))
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.entry_id != own_entry_id
    }

    def leads_back(source) -> bool:
        pending, visited = [source], set()
        while pending:
            entity_id = pending.pop()
            if entity_id == own_entity_id:
                return True
            if entity_id not in visited:
                visited.add(entity_id)
                pending.extend(graph.get(entity_id, []))
        return False

    return {source for source in as_cal_id_list(selected) if leads_back(source)}
