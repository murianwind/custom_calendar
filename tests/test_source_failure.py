"""Feature: 원본 하나가 실패해도 나머지 원본으로 일정 보여 주기

  Custom Calendar는 여러 원본(달력·할일목록)을 묶는다.
  원본 하나가 조회에 실패하거나 unavailable이어도 나머지 원본의 일정은 보여야 한다.
  조회할 수 있는 원본이 모두 실패하면, 동기화 중 값이 비었다 채워지는 깜빡임을 막기 위해
  이전에 보이던 일정을 그대로 두고, 달력 화면에는 빈 목록을 돌려준다.
"""
from datetime import date, timedelta

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.custom_calendar.const import DOMAIN

from .helpers import ENTITY_ID, entity_of, given_custom_calendar

HOME = "calendar.home"
WORK = "calendar.work"
CHORES = "todo.chores"


def _in_hours(hours: int):
    start = dt_util.now() + timedelta(hours=hours)
    return start, start + timedelta(hours=1)


def _current_message(hass: HomeAssistant):
    return hass.states.get(ENTITY_ID).attributes.get("message")


async def _when_refreshed(hass: HomeAssistant) -> None:
    """When 갱신이 일어난다."""
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()


async def _when_calendar_view_requests_december(hass: HomeAssistant):
    """When 달력 화면이 12월 일정을 요청한다."""
    start = dt_util.start_of_local_day(date(2026, 12, 1))
    return await entity_of(hass).async_get_events(hass, start, start + timedelta(days=31))


async def test_failed_source_does_not_hide_other_source(hass: HomeAssistant, sources) -> None:
    """Scenario: 원본 두 개 중 하나만 실패하면 성공한 원본으로 현재 일정을 정한다."""
    # Given 집 달력의 치과가 현재 일정으로 보이고 있다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(3))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "치과"
    # And 회사 달력에 더 가까운 회의가 생겼고, 집 달력은 조회에 실패한다
    sources.add_event(WORK, "회의", *_in_hours(1))
    sources.fail(HOME)

    await _when_refreshed(hass)

    # Then 회사 달력의 회의가 현재 일정으로 보인다
    assert _current_message(hass) == "회의"


async def test_failed_todo_list_does_not_hide_calendar(hass: HomeAssistant, sources) -> None:
    """Scenario: 할일목록이 실패해도 달력의 일정이 현재 일정이 된다."""
    # Given 할일목록은 조회에 실패하고, 집 달력에는 2시간 뒤 치과가 있다
    sources.add_calendar(HOME)
    sources.add_todo_list(CHORES)
    sources.add_event(HOME, "치과", *_in_hours(2))
    sources.fail(CHORES)

    # When 달력과 할일목록을 묶은 Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [HOME, CHORES])

    # Then 치과가 현재 일정으로 보인다
    assert _current_message(hass) == "치과"


async def test_unavailable_source_is_not_queried(hass: HomeAssistant, sources) -> None:
    """Scenario: unavailable 상태인 원본은 조회하지 않는다."""
    # Given 집 달력은 unavailable이고, 회사 달력에는 2시간 뒤 회의가 있다
    sources.add_calendar(HOME, state=STATE_UNAVAILABLE)
    sources.add_calendar(WORK)
    sources.add_event(WORK, "회의", *_in_hours(2))

    # When 두 달력을 묶은 Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [HOME, WORK])

    # Then 집 달력에는 조회를 보내지 않는다
    assert HOME not in sources.queried
    # And 회의가 현재 일정으로 보인다
    assert _current_message(hass) == "회의"
    # And Custom Calendar 자체는 계속 사용 가능하다
    assert hass.states.get(ENTITY_ID).state != STATE_UNAVAILABLE


async def test_recovered_source_is_reflected_again(hass: HomeAssistant, sources) -> None:
    """Scenario: 실패했던 원본이 복구되면 다음 갱신에서 그 일정이 다시 반영된다."""
    # Given 집 달력은 조회에 실패해 회사 달력의 회의가 현재 일정으로 보인다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(1))
    sources.add_event(WORK, "회의", *_in_hours(3))
    sources.fail(HOME)
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "회의"
    # And 이제 집 달력이 복구됐다
    sources.recover(HOME)

    await _when_refreshed(hass)

    # Then 더 가까운 치과가 현재 일정으로 보인다
    assert _current_message(hass) == "치과"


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


async def test_calendar_view_shows_events_of_healthy_sources(hass: HomeAssistant, sources) -> None:
    """Scenario: 달력 화면도 실패한 원본만 빼고 나머지 일정을 보여 준다."""
    # Given 집 달력은 실패하고, 회사 달력에 12월 20일 회의가 있다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    meeting = dt_util.start_of_local_day(date(2026, 12, 20)) + timedelta(hours=10)
    sources.add_event(WORK, "회의", meeting, meeting + timedelta(hours=1))
    sources.fail(HOME)
    await given_custom_calendar(hass, [HOME, WORK])

    events = await _when_calendar_view_requests_december(hass)

    # Then 회사 달력의 회의가 나온다
    assert [e.summary for e in events] == ["회의"]


async def test_calendar_view_is_empty_when_all_sources_fail(hass: HomeAssistant, sources) -> None:
    """Scenario: 원본이 모두 실패하면 달력 화면에는 빈 목록을 돌려준다."""
    # Given 집 달력이 조회에 실패한다
    sources.add_calendar(HOME)
    sources.fail(HOME)
    await given_custom_calendar(hass, [HOME])

    events = await _when_calendar_view_requests_december(hass)

    # Then 오류 없이 빈 목록이 나온다
    assert events == []
