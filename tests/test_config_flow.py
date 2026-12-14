"""Feature: 설정 화면에서 오프셋 구분자 검증

  오프셋 구분자(기본 "!!")는 일정 제목에서 미리 알림 분을 찾는 표시다.
  빈 문자열이면 모든 제목에 들어 있는 것으로 보여 오프셋 검사가 엉뚱하게 동작하므로,
  처음 설정과 구성 화면 모두에서 1자 이상만 받는다.
"""
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from custom_components.custom_calendar.const import CONF_CAL_ID, CONF_OFFSET, DOMAIN

from .helpers import given_custom_calendar

HOME = "calendar.home"


async def _when_user_submits(hass: HomeAssistant, offset: str):
    """When 처음 설정 화면에서 오프셋 구분자를 offset으로 입력해 제출한다."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CAL_ID: [HOME], "name": "family", "unique_id": "family", CONF_OFFSET: offset},
    )


async def test_initial_setup_rejects_empty_offset(hass: HomeAssistant, sources) -> None:
    """Scenario: 처음 설정에서 빈 오프셋 구분자는 받지 않는다."""
    # Given 집 달력이 있다
    sources.add_calendar(HOME)

    # When / Then 빈 오프셋 구분자로 제출하면 입력 오류가 난다
    with pytest.raises(InvalidData):
        await _when_user_submits(hass, "")


async def test_initial_setup_accepts_one_character_offset(hass: HomeAssistant, sources) -> None:
    """Scenario: 처음 설정에서 1자 오프셋 구분자는 받는다."""
    # Given 집 달력이 있다
    sources.add_calendar(HOME)

    # When 오프셋 구분자를 "#"로 제출한다
    result = await _when_user_submits(hass, "#")

    # Then 항목이 만들어진다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OFFSET] == "#"


async def test_options_reject_empty_offset(hass: HomeAssistant, sources) -> None:
    """Scenario: 구성 화면에서도 빈 오프셋 구분자는 받지 않는다."""
    # Given 집 달력을 묶은 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME])

    # When 구성 화면에서 오프셋 구분자를 비워 제출하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    # Then 입력 오류가 난다
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_CAL_ID: [HOME], CONF_OFFSET: ""}
        )
