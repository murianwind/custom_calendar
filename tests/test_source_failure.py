"""Feature: 원본 조회 실패에 대처하기

  원본이 실패하면 동기화 중 값이 비었다 채워지는 깜빡임을 막기 위해
  이전에 보이던 일정을 그대로 두고, 달력 화면에는 빈 목록을 돌려준다.
"""
from datetime import date, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.custom_calendar.const import DOMAIN

from .helpers import ENTITY_ID, entity_of, given_custom_calendar

HOME = "calendar.home"
WORK = "calendar.work"


def _in_hours(hours: int):
    start = dt_util.now() + timedelta(hours=hours)
    return start, start + timedelta(hours=1)


def _current_message(hass: HomeAssistant):
    return hass.states.get(ENTITY_ID).attributes.get("message")


async def _when_refreshed(hass: HomeAssistant) -> None:
    """When 갱신이 일어난다."""
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()


async def test_all_sources_failing_keeps_previous_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 원본이 모두 실패하면 이전에 보이던 일정을 그대로 둔다."""
    # Given 집 달력의 치과가 현재 일정으로 보이고 있다
    sources.add_calendar(HOME)
    sources.add_event(HOME, "치과", *_in_hours(2))
    await given_custom_calendar(hass, [HOME])
    assert _current_message(hass) == "치과"
    # And 이제 집 달력이 동기화 중이라 조회에 실패한다
    sources.fail(HOME, "Sync from server has not completed")

    await _when_refreshed(hass)

    # Then 치과가 그대로 보인다
    assert _current_message(hass) == "치과"


async def test_one_failing_source_blocks_the_whole_update(hass: HomeAssistant, sources) -> None:
    """Scenario: 원본 두 개 중 하나만 실패해도 지금은 갱신 전체가 실패한다.

    현재 동작을 고정하는 시나리오다. 실패한 원본만 건너뛰는 수정(#2)에서
    "성공한 원본의 일정이 보인다"로 기대 결과를 바꾼다.
    """
    # Given 집 달력의 치과가 현재 일정으로 보이고 있다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(3))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "치과"
    # And 회사 달력에 더 가까운 회의가 생겼지만, 집 달력은 조회에 실패한다
    sources.add_event(WORK, "회의", *_in_hours(1))
    sources.fail(HOME)

    await _when_refreshed(hass)

    # Then 회의는 반영되지 않고 이전 일정(치과)이 그대로 남는다
    assert _current_message(hass) == "치과"


async def test_calendar_view_is_empty_when_all_sources_fail(hass: HomeAssistant, sources) -> None:
    """Scenario: 원본이 모두 실패하면 달력 화면에는 빈 목록을 돌려준다."""
    # Given 집 달력이 조회에 실패한다
    sources.add_calendar(HOME)
    sources.fail(HOME)
    await given_custom_calendar(hass, [HOME])

    # When 달력 화면이 12월 일정을 요청한다
    start = dt_util.start_of_local_day(date(2026, 12, 1))
    events = await entity_of(hass).async_get_events(hass, start, start + timedelta(days=31))

    # Then 오류 없이 빈 목록이 나온다
    assert events == []
