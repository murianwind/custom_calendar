"""Feature: 설정 화면에서 오프셋 구분자 검증

  오프셋 구분자(기본 "!!")는 일정 제목에서 미리 알림 분을 찾는 표시다.
  빈 문자열이나 공백뿐이면 거의 모든 제목에 들어 있는 것으로 보여 오프셋 검사가
  엉뚱하게 동작하므로, 처음 설정과 구성 화면 모두에서 공백 아닌 글자가 있어야 받는다.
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


@pytest.mark.parametrize("offset", ["", "   "], ids=["빈 값", "공백만"])
async def test_initial_setup_rejects_blank_offset(hass: HomeAssistant, sources, offset) -> None:
    """Scenario Outline: 처음 설정에서 비었거나 공백뿐인 오프셋 구분자는 받지 않는다."""
    # Given 집 달력이 있다
    sources.add_calendar(HOME)

    # When / Then 그런 오프셋 구분자로 제출하면 입력 오류가 난다
    with pytest.raises(InvalidData):
        await _when_user_submits(hass, offset)


@pytest.mark.parametrize("offset", ["#", " !! "], ids=["1자", "앞뒤 공백 포함"])
async def test_initial_setup_accepts_offset_with_visible_character(
    hass: HomeAssistant, sources, offset
) -> None:
    """Scenario Outline: 처음 설정에서 공백 아닌 글자가 있는 오프셋 구분자는 그대로 받는다."""
    # Given 집 달력이 있다
    sources.add_calendar(HOME)

    # When 그런 오프셋 구분자로 제출한다
    result = await _when_user_submits(hass, offset)

    # Then 입력한 그대로 항목이 만들어진다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OFFSET] == offset


@pytest.mark.parametrize("offset", ["", "   "], ids=["빈 값", "공백만"])
async def test_options_reject_blank_offset(hass: HomeAssistant, sources, offset) -> None:
    """Scenario Outline: 구성 화면에서도 비었거나 공백뿐인 오프셋 구분자는 받지 않는다."""
    # Given 집 달력을 묶은 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME])

    # When 구성 화면에서 그런 오프셋 구분자로 제출하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    # Then 입력 오류가 난다
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_CAL_ID: [HOME], CONF_OFFSET: offset}
        )
