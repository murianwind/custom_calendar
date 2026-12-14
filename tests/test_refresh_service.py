"""Feature: custom_calendar.refresh 서비스로 모든 Custom Calendar 즉시 갱신

  원본 달력에 일정이 새로 생겨도 다음 주기 전에는 반영되지 않는다.
  사용자는 refresh 서비스를 불러 바로 반영되게 할 수 있어야 한다.
"""
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from custom_components.custom_calendar.const import DOMAIN, SIGNAL_REFRESH

from .helpers import ENTITY_ID, given_custom_calendar

SOURCE = "calendar.home"


async def _given_new_event_after_setup(hass: HomeAssistant, sources) -> None:
    """Given 설정 뒤 원본 달력에 일정이 새로 생겼다."""
    sources.add_calendar(SOURCE)
    await given_custom_calendar(hass, [SOURCE])
    assert hass.states.get(ENTITY_ID).attributes.get("message") is None
    start = dt_util.now() + timedelta(hours=1)
    sources.add_event(SOURCE, "치과", start, start + timedelta(hours=1))


async def test_refresh_service_reflects_new_event(hass: HomeAssistant, sources) -> None:
    """Scenario: refresh 서비스를 부르면 새 일정이 바로 반영된다."""
    await _given_new_event_after_setup(hass, sources)

    # When 사용자가 custom_calendar.refresh 서비스를 부른다
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()

    # Then 새 일정이 현재 일정으로 보인다
    assert hass.states.get(ENTITY_ID).attributes["message"] == "치과"


async def test_shared_refresh_signal_reaches_entities(hass: HomeAssistant, sources) -> None:
    """Scenario: 공용 갱신 신호를 보내면 엔티티가 갱신된다.

    서비스와 엔티티가 같은 신호 정의를 써야 한쪽만 바뀌어도 갱신이 끊기지 않는다.
    """
    await _given_new_event_after_setup(hass, sources)

    # When 공용으로 정의된 갱신 신호가 보내진다
    async_dispatcher_send(hass, SIGNAL_REFRESH)
    await hass.async_block_till_done()

    # Then 새 일정이 현재 일정으로 보인다
    assert hass.states.get(ENTITY_ID).attributes["message"] == "치과"
