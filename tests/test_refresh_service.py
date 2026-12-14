"""Feature: custom_calendar.refresh 서비스로 모든 Custom Calendar 즉시 갱신

  원본 달력에 일정이 새로 생겨도 다음 주기 전에는 반영되지 않는다.
  사용자는 refresh 서비스를 불러 바로 반영되게 할 수 있어야 한다.
  서비스는 마지막 Custom Calendar가 지워질 때 함께 정리된다.
"""
from datetime import timedelta

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.util import dt as dt_util

from custom_components.custom_calendar.const import DOMAIN, SIGNAL_REFRESH

from .helpers import ENTITY_ID, given_custom_calendar

SOURCE = "calendar.home"


def _add_event_in_an_hour(sources, summary: str) -> None:
    start = dt_util.now() + timedelta(hours=1)
    sources.add_event(SOURCE, summary, start, start + timedelta(hours=1))


def _message(hass: HomeAssistant, entity_id: str = ENTITY_ID):
    return hass.states.get(entity_id).attributes.get("message")


async def _given_new_event_after_setup(hass: HomeAssistant, sources) -> None:
    """Given 설정 뒤 원본 달력에 일정이 새로 생겼다."""
    sources.add_calendar(SOURCE)
    await given_custom_calendar(hass, [SOURCE])
    assert _message(hass) is None
    _add_event_in_an_hour(sources, "치과")


async def _when_refresh_service_called(hass: HomeAssistant) -> None:
    """When 사용자가 custom_calendar.refresh 서비스를 부른다."""
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()


async def test_refresh_service_reflects_new_event(hass: HomeAssistant, sources) -> None:
    """Scenario: refresh 서비스를 부르면 새 일정이 바로 반영된다."""
    await _given_new_event_after_setup(hass, sources)

    await _when_refresh_service_called(hass)

    # Then 새 일정이 현재 일정으로 보인다
    assert _message(hass) == "치과"


async def test_refresh_service_sends_shared_signal(hass: HomeAssistant, sources) -> None:
    """Scenario: refresh 서비스는 공용으로 정의된 갱신 신호를 보낸다.

    아래 시나리오(엔티티가 그 신호를 듣는다)와 함께, 보내는 쪽과 듣는 쪽이
    같은 정의를 쓰는지 확인한다.
    """
    sources.add_calendar(SOURCE)
    await given_custom_calendar(hass, [SOURCE])
    received = []
    unsub = async_dispatcher_connect(hass, SIGNAL_REFRESH, callback(lambda: received.append(True)))

    await _when_refresh_service_called(hass)
    unsub()

    # Then 공용 갱신 신호가 한 번 보내진다
    assert received == [True]


async def test_shared_refresh_signal_reaches_entities(hass: HomeAssistant, sources) -> None:
    """Scenario: 공용 갱신 신호를 보내면 엔티티가 갱신된다."""
    await _given_new_event_after_setup(hass, sources)

    # When 공용으로 정의된 갱신 신호가 보내진다
    async_dispatcher_send(hass, SIGNAL_REFRESH)
    await hass.async_block_till_done()

    # Then 새 일정이 현재 일정으로 보인다
    assert _message(hass) == "치과"


async def test_one_call_refreshes_every_custom_calendar(hass: HomeAssistant, sources) -> None:
    """Scenario: 서비스를 한 번 부르면 Custom Calendar 모두가 갱신된다."""
    # Given 같은 원본을 쓰는 Custom Calendar 두 개가 있고, 설정 뒤 일정이 생겼다
    sources.add_calendar(SOURCE)
    await given_custom_calendar(hass, [SOURCE], unique_id="family")
    await given_custom_calendar(hass, [SOURCE], unique_id="dentist")
    _add_event_in_an_hour(sources, "치과")

    await _when_refresh_service_called(hass)

    # Then 두 Custom Calendar 모두 새 일정을 보인다
    assert _message(hass, "calendar.family") == "치과"
    assert _message(hass, "calendar.dentist") == "치과"


async def test_service_is_removed_with_last_entry(hass: HomeAssistant, sources) -> None:
    """Scenario: 마지막 Custom Calendar를 지우면 refresh 서비스도 사라진다."""
    sources.add_calendar(SOURCE)
    entry = await given_custom_calendar(hass, [SOURCE])

    # When 사용자가 마지막 Custom Calendar 설정을 내린다
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Then refresh 서비스가 더는 없다
    assert not hass.services.has_service(DOMAIN, "refresh")
    # And 남은 갱신 신호가 와도 오류 없이 지나간다
    async_dispatcher_send(hass, SIGNAL_REFRESH)
    await hass.async_block_till_done()
