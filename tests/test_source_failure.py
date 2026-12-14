"""Feature: 원본 하나가 실패해도 나머지 원본으로 일정 보여 주기

  Custom Calendar는 여러 원본(달력·할일목록)을 묶는다.
  원본 하나가 조회에 실패하거나 unavailable/unknown이어도 나머지 원본의 일정은 보여야 한다.
  실패한 원본은 동기화 중 값이 비었다 채워지는 깜빡임을 막기 위해, 현재 일정을 정할 때
  그 원본에서 마지막으로 받은 일정(아직 끝나지 않은 것)을 대신 쓴다.
  달력 화면은 요청 기간이 매번 달라 직전 값을 쓰지 않고, 정상 원본의 일정만 보여 준다.
  계속 실패하는 원본은 경고를 한 번만 남기고, 동기화 미완료는 debug로만 남긴다.
  원본들은 동시에 조회해, 느린 원본이 있어도 갱신 시간이 원본 수만큼 늘지 않게 한다.
"""
import logging
from datetime import date, datetime, timedelta

import pytest
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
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


async def test_failed_source_keeps_its_previous_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 현재 일정을 준 원본이 잠시 실패해도 그 일정이 그대로 보인다."""
    # Given 집 달력의 치과가 현재 일정이고, 회사 달력에는 일정이 없다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(2))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "치과"
    # And 이제 집 달력이 동기화 중이라 조회에 실패한다
    sources.fail(HOME, "Sync from server has not completed")

    await _when_refreshed(hass)

    # Then 치과가 그대로 보인다
    assert _current_message(hass) == "치과"


async def test_previous_event_of_failed_source_is_dropped_once_ended(
    hass: HomeAssistant, sources, freezer
) -> None:
    """Scenario: 실패한 원본의 직전 일정이라도 이미 끝났으면 쓰지 않는다."""
    # Given 집 달력의 치과(1시간 뒤 시작, 1시간짜리)가 현재 일정이고, 회사 달력에는 5시간 뒤 회의가 있다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(1))
    sources.add_event(WORK, "회의", *_in_hours(5))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "치과"
    # And 집 달력이 실패하는 동안 3시간이 지나 치과가 끝났다
    sources.fail(HOME)
    freezer.tick(timedelta(hours=3))

    await _when_refreshed(hass)

    # Then 회의가 현재 일정으로 보인다
    assert _current_message(hass) == "회의"


@pytest.mark.parametrize("not_ready_state", [STATE_UNAVAILABLE, STATE_UNKNOWN])
async def test_all_sources_not_ready_keeps_previous_event(
    hass: HomeAssistant, sources, not_ready_state
) -> None:
    """Scenario Outline: 원본이 모두 준비되지 않은 상태가 되면 이전 일정을 그대로 둔다."""
    # Given 집 달력의 치과가 현재 일정으로 보이고 있다
    sources.add_calendar(HOME)
    sources.add_event(HOME, "치과", *_in_hours(2))
    await given_custom_calendar(hass, [HOME])
    assert _current_message(hass) == "치과"
    # And 이제 집 달력이 unavailable 또는 unknown이 됐다
    hass.states.async_set(HOME, not_ready_state)

    await _when_refreshed(hass)

    # Then 치과가 그대로 보이고 Custom Calendar도 사용 가능하다
    assert _current_message(hass) == "치과"
    assert hass.states.get(ENTITY_ID).state != STATE_UNAVAILABLE


async def test_source_removed_during_refresh_is_skipped(hass: HomeAssistant, sources) -> None:
    """Scenario: 갱신 도중 원본 엔티티가 사라져도 나머지 원본의 일정이 반영된다."""
    # Given 집 달력에 2시간 뒤 치과, 회사 달력에 1시간 뒤 회의가 있다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(2))
    sources.add_event(WORK, "회의", *_in_hours(1))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "회의"
    # And 집 달력에 새 일정이 생겼고, 집 달력을 조회하는 순간 회사 달력이 지워진다
    sources.add_event(HOME, "장보기", *_in_hours(0))
    sources.remove_when_queried(HOME, WORK)

    await _when_refreshed(hass)

    # Then 오류 없이 집 달력의 장보기가 현재 일정으로 보인다
    assert _current_message(hass) == "장보기"


async def test_sync_not_completed_is_logged_only_at_debug(
    hass: HomeAssistant, sources, caplog
) -> None:
    """Scenario: 동기화 미완료 실패는 경고 없이 debug로만 남는다."""
    # Given 집 달력이 동기화 중이라 조회에 실패한다
    sources.add_calendar(HOME)
    sources.fail(HOME, "Sync from server has not completed")
    caplog.set_level(logging.DEBUG, logger="custom_components.custom_calendar")

    # When Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [HOME])

    # Then 경고 이상의 기록은 없고 debug 기록만 있다
    records = [r for r in caplog.records if HOME in r.getMessage()]
    assert records
    assert all(r.levelno == logging.DEBUG for r in records)


async def test_repeated_failure_warns_once_until_recovered(
    hass: HomeAssistant, sources, caplog
) -> None:
    """Scenario: 계속 실패하는 원본은 경고를 한 번만 남기고, 복구 뒤 다시 실패하면 또 남긴다."""
    # Given 집 달력이 조회에 실패한다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.fail(HOME)
    await given_custom_calendar(hass, [HOME, WORK])

    # When 실패가 이어지는 동안 두 번 더 갱신된다
    await _when_refreshed(hass)
    await _when_refreshed(hass)

    # Then 집 달력 실패 경고는 한 번뿐이다
    assert _warnings_about(caplog, HOME) == 1

    # When 집 달력이 복구됐다가 다시 실패한다
    sources.recover(HOME)
    await _when_refreshed(hass)
    sources.fail(HOME)
    await _when_refreshed(hass)

    # Then 경고가 한 번 더 남는다
    assert _warnings_about(caplog, HOME) == 2


async def test_calendar_and_todo_events_are_merged(hass: HomeAssistant, sources) -> None:
    """Scenario: 달력과 할일목록이 모두 성공하면 두 원본의 항목을 합쳐 가장 이른 것을 고른다."""
    # Given 집 달력에 3시간 뒤 치과, 할일목록에 1시간 뒤 마감인 택배 받기가 있다
    sources.add_calendar(HOME)
    sources.add_todo_list(CHORES)
    sources.add_event(HOME, "치과", *_in_hours(3))
    sources.add_item(CHORES, "택배 받기", due=_in_hours(1)[0])

    # When 두 원본을 묶은 Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [HOME, CHORES])

    # Then 더 이른 택배 받기가 현재 일정이다
    assert _current_message(hass) == "택배 받기"


async def test_sources_are_queried_concurrently(hass: HomeAssistant, sources) -> None:
    """Scenario: 원본들을 동시에 조회한다."""
    # Given 집 달력은 회사 달력 조회가 시작돼야 답하고, 두 달력에 일정이 하나씩 있다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(1))
    sources.add_event(WORK, "회의", *_in_hours(2))
    sources.answer_only_after(HOME, WORK)

    # When 두 달력을 묶은 Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [HOME, WORK])

    # Then 집 달력도 답해서 치과가 현재 일정으로 보인다
    assert _current_message(hass) == "치과"


async def test_ended_previous_event_and_empty_other_source_clear_current_event(
    hass: HomeAssistant, sources, freezer
) -> None:
    """Scenario: 실패한 원본의 직전 일정이 끝났고 다른 원본에 일정이 없으면 현재 일정은 비운다."""
    # Given 집 달력의 치과(1시간 뒤 시작, 1시간짜리)가 현재 일정이고, 회사 달력에는 일정이 없다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "치과", *_in_hours(1))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "치과"
    # And 집 달력이 실패하는 동안 3시간이 지나 치과가 끝났다
    sources.fail(HOME)
    freezer.tick(timedelta(hours=3))

    await _when_refreshed(hass)

    # Then 현재 일정이 비어 있다
    assert _current_message(hass) is None


async def test_previous_all_day_event_of_failed_source_is_kept_until_the_day_ends(
    hass: HomeAssistant, sources, freezer
) -> None:
    """Scenario: 실패한 원본의 직전 종일 일정은 그날이 끝날 때까지 쓴다."""
    # Given 지금은 12월 14일 오전 9시이고, 집 달력에 12월 14일 종일 일정 생일이 있다
    freezer.move_to(datetime(2026, 12, 14, 9, 0, tzinfo=dt_util.get_default_time_zone()))
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.add_event(HOME, "생일", date(2026, 12, 14), date(2026, 12, 15))
    await given_custom_calendar(hass, [HOME, WORK])
    assert _current_message(hass) == "생일"
    # And 이제 집 달력이 실패한다
    sources.fail(HOME)

    # When 같은 날 밤 11시에 갱신된다
    freezer.move_to(datetime(2026, 12, 14, 23, 0, tzinfo=dt_util.get_default_time_zone()))
    await _when_refreshed(hass)
    # Then 생일이 그대로 보인다
    assert _current_message(hass) == "생일"

    # When 다음 날 오전 1시에 갱신된다
    freezer.move_to(datetime(2026, 12, 15, 1, 0, tzinfo=dt_util.get_default_time_zone()))
    await _when_refreshed(hass)
    # Then 생일은 더 이상 보이지 않는다
    assert _current_message(hass) is None


async def test_calendar_view_success_does_not_reset_failure_warning(
    hass: HomeAssistant, sources, caplog
) -> None:
    """Scenario: 달력 화면 조회가 성공해도 정기 갱신의 실패 경고 상태는 풀리지 않는다."""
    # Given 집 달력이 실패해 정기 갱신에서 경고가 한 번 남았다
    sources.add_calendar(HOME)
    sources.add_calendar(WORK)
    sources.fail(HOME)
    await given_custom_calendar(hass, [HOME, WORK])
    assert _warnings_about(caplog, HOME) == 1

    # When 집 달력이 실패하는 중에 달력 화면이 조회된다
    await _when_calendar_view_requests_december(hass)
    # Then 경고가 더 남지 않는다
    assert _warnings_about(caplog, HOME) == 1

    # When 달력 화면 조회만 잠깐 성공한 뒤 정기 갱신은 다시 실패한다
    sources.recover(HOME)
    await _when_calendar_view_requests_december(hass)
    sources.fail(HOME)
    await _when_refreshed(hass)
    # Then 같은 실패가 이어진 것이므로 경고가 더 남지 않는다
    assert _warnings_about(caplog, HOME) == 1


async def test_calendar_view_warns_about_failure_not_yet_reported(
    hass: HomeAssistant, sources, caplog
) -> None:
    """Scenario: 정기 갱신이 아직 알리지 않은 원본 실패는 달력 화면 조회에서 경고로 남는다."""
    # Given 집 달력은 정기 갱신 때는 정상이었다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME])
    assert _warnings_about(caplog, HOME) == 0

    # When 집 달력이 실패하는 중에 달력 화면이 조회된다
    sources.fail(HOME)
    await _when_calendar_view_requests_december(hass)

    # Then 경고가 한 번 남는다
    assert _warnings_about(caplog, HOME) == 1


async def test_calendar_view_and_refresh_warn_once_for_continuing_failure(
    hass: HomeAssistant, sources, caplog
) -> None:
    """Scenario: 실패가 이어지는 동안에는 화면 조회와 정기 갱신을 합쳐 경고가 한 번만 남는다."""
    # Given 집 달력은 정기 갱신 때는 정상이었다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME])

    # When 집 달력이 실패하는 중에 달력 화면이 두 번 조회되고, 정기 갱신도 실패한다
    sources.fail(HOME)
    await _when_calendar_view_requests_december(hass)
    await _when_calendar_view_requests_december(hass)
    await _when_refreshed(hass)

    # Then 경고는 한 번만 남는다
    assert _warnings_about(caplog, HOME) == 1

    # When 정기 갱신이 다시 성공한 뒤 화면 조회에서 또 실패한다
    sources.recover(HOME)
    await _when_refreshed(hass)
    sources.fail(HOME)
    await _when_calendar_view_requests_december(hass)

    # Then 새 실패로 보고 경고가 다시 남는다
    assert _warnings_about(caplog, HOME) == 2


async def test_calendar_view_logs_sync_not_completed_only_at_debug(
    hass: HomeAssistant, sources, caplog
) -> None:
    """Scenario: 달력 화면 조회에서도 동기화 미완료 실패는 debug로만 남는다."""
    # Given 집 달력은 정기 갱신 때는 정상이었다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME])
    caplog.set_level(logging.DEBUG, logger="custom_components.custom_calendar")
    caplog.clear()

    # When 집 달력이 동기화 중이라 실패하는 중에 달력 화면이 조회된다
    sources.fail(HOME, "Sync from server has not completed")
    await _when_calendar_view_requests_december(hass)

    # Then 경고 이상의 기록은 없고 debug 기록만 있다
    records = [r for r in caplog.records if HOME in r.getMessage()]
    assert records
    assert all(r.levelno == logging.DEBUG for r in records)


def _warnings_about(caplog, entity_id: str) -> int:
    return sum(
        1 for r in caplog.records
        if r.levelno == logging.WARNING and entity_id in r.getMessage()
    )
