"""Feature: 할일목록 항목을 달력 일정으로 보여 주기

  마감일이 있는 할일은 달력 일정으로 바뀐다.
  마감 '날짜'만 있으면 그날 종일 일정, 마감 '시각'이 있으면 그 시각부터 30분 일정이다.
  완료한 할일은 제목 앞에 ✅가 붙는다. 마감일이 없거나 검색어에 맞지 않으면 빠진다.
  요청한 기간과 겹치는 할일만 나온다.
  현재 일정(엔티티 상태)을 정할 때는 완료한 할일은 빼고, 기간이 지난 할일도 빠진다.
  완료한 할일은 달력 화면에서만 ✅와 함께 보인다.
"""
from datetime import date, datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .helpers import ENTITY_ID, entity_of, given_custom_calendar

TODO = "todo.chores"
HOME = "calendar.home"


async def _events_for(hass: HomeAssistant, start, end, **options):
    """Given 할일목록 하나를 원본으로 둔 Custom Calendar가 있다.
    When 달력 화면이 start~end 기간의 일정을 요청한다."""
    await given_custom_calendar(hass, [TODO], **options)
    return await entity_of(hass).async_get_events(hass, start, end)


def _month_range():
    start = dt_util.start_of_local_day(date(2026, 12, 1))
    return start, start + timedelta(days=31)


async def test_due_date_becomes_all_day_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감 날짜만 있는 할일은 그날 종일 일정이 된다."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "분리수거", due=date(2026, 12, 20))

    events = await _events_for(hass, *_month_range())

    assert [(e.summary, e.start, e.end) for e in events] == [
        ("분리수거", date(2026, 12, 20), date(2026, 12, 21))
    ]


async def test_due_time_becomes_thirty_minute_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감 시각이 있는 할일은 그 시각부터 30분 일정이 된다."""
    due = dt_util.as_local(datetime(2026, 12, 20, 18, 0, tzinfo=dt_util.get_default_time_zone()))
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "택배 반품", due=due, description="편의점")

    events = await _events_for(hass, *_month_range())

    assert len(events) == 1
    assert events[0].start == due
    assert events[0].end == due + timedelta(minutes=30)
    assert events[0].description == "편의점"


async def test_completed_item_is_marked(hass: HomeAssistant, sources) -> None:
    """Scenario: 완료한 할일은 제목 앞에 ✅가 붙는다."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "청소", due=date(2026, 12, 10), status="completed")

    events = await _events_for(hass, *_month_range())

    assert [e.summary for e in events] == ["✅ 청소"]


async def test_item_without_due_is_left_out(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감일이 없는 할일은 일정으로 만들지 않는다."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "언젠가 할 일")

    events = await _events_for(hass, *_month_range())

    assert events == []


async def test_search_word_filters_items(hass: HomeAssistant, sources) -> None:
    """Scenario: 검색어가 있으면 제목에 그 말이 든 할일만 나온다(대소문자 무시)."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "GYM 등록", due=date(2026, 12, 20))
    sources.add_item(TODO, "분리수거", due=date(2026, 12, 20))

    events = await _events_for(hass, *_month_range(), search="gym")

    assert [e.summary for e in events] == ["GYM 등록"]


@pytest.mark.parametrize(
    ("due", "expected"),
    [
        (date(2026, 11, 30), []),            # 경계 바로 밖: 12월 1일 0시에 끝남
        (date(2026, 12, 1), ["분리수거"]),    # 경계: 기간 첫날
        (date(2026, 12, 31), ["분리수거"]),   # 경계: 기간 마지막 날
        (date(2027, 1, 1), []),              # 경계 바로 밖: 기간이 끝나는 날
        (date(2026, 9, 1), []),              # 몇 달 전 마감
    ],
    ids=["11월 30일", "12월 1일", "12월 31일", "1월 1일", "9월 1일"],
)
async def test_only_items_overlapping_requested_range_are_returned(
    hass: HomeAssistant, sources, due, expected
) -> None:
    """Scenario Outline: 달력 화면에는 요청한 기간과 겹치는 할일만 나온다."""
    # Given 할일목록에 마감일이 due인 할일이 있다
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "분리수거", due=due)

    # When 달력 화면이 12월 일정을 요청한다
    events = await _events_for(hass, *_month_range())

    # Then 기간과 겹칠 때만 나온다
    assert [e.summary for e in events] == expected


@pytest.fixture
def morning_of_dec_14(hass, freezer):
    """Given 지금은 12월 14일 오전 9시다.

    hass를 먼저 받아 HA 시간대가 정해진 뒤 그 시간대의 9시로 옮긴다
    (hass보다 먼저 실행되면 기본 시간대(UTC)의 9시가 된다)."""
    freezer.move_to(datetime(2026, 12, 14, 9, 0, tzinfo=dt_util.get_default_time_zone()))


def _in_hours(hours: int):
    start = dt_util.now() + timedelta(hours=hours)
    return start, start + timedelta(hours=1)


def _current_message(hass: HomeAssistant):
    return hass.states.get(ENTITY_ID).attributes.get("message")


async def _given_calendar_and_todo_list(hass: HomeAssistant) -> None:
    """When 집 달력과 할일목록을 묶은 Custom Calendar가 갱신된다."""
    await given_custom_calendar(hass, [HOME, TODO])


@pytest.mark.usefixtures("morning_of_dec_14")
async def test_completed_item_is_not_current_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 오늘 마감인 할일을 이미 완료했으면 현재 일정이 되지 않는다."""
    # Given 오늘 마감인 청소는 완료했고, 집 달력에 3시간 뒤 치과가 있다
    sources.add_calendar(HOME)
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "청소", due=date(2026, 12, 14), status="completed")
    sources.add_event(HOME, "치과", *_in_hours(3))

    await _given_calendar_and_todo_list(hass)

    # Then 치과가 현재 일정이다
    assert _current_message(hass) == "치과"


@pytest.mark.usefixtures("morning_of_dec_14")
async def test_overdue_unfinished_item_is_not_current_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감이 지난 미완료 할일은 현재 일정이 되지 않는다."""
    # Given 9월 1일 마감인 청소를 아직 안 했고, 집 달력에 3시간 뒤 치과가 있다
    sources.add_calendar(HOME)
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "청소", due=date(2026, 9, 1))
    sources.add_event(HOME, "치과", *_in_hours(3))

    await _given_calendar_and_todo_list(hass)

    # Then 치과가 현재 일정이다
    assert _current_message(hass) == "치과"


@pytest.mark.usefixtures("morning_of_dec_14")
async def test_unfinished_item_due_today_is_current_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 오늘 마감인 미완료 할일은 오늘 종일 일정이라 현재 일정이 된다."""
    # Given 오늘 마감인 분리수거를 아직 안 했고, 집 달력에 3시간 뒤 치과가 있다
    sources.add_calendar(HOME)
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "분리수거", due=date(2026, 12, 14))
    sources.add_event(HOME, "치과", *_in_hours(3))

    await _given_calendar_and_todo_list(hass)

    # Then 분리수거가 현재 일정이다
    assert _current_message(hass) == "분리수거"


@pytest.mark.usefixtures("morning_of_dec_14")
async def test_only_completed_items_leave_no_current_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 남은 할일이 모두 완료한 것뿐이면 현재 일정이 없다."""
    # Given 할일목록에 완료한 청소만 있다
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "청소", due=date(2026, 12, 15), status="completed")

    # When 할일목록만 묶은 Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [TODO])

    # Then 현재 일정이 없다
    assert _current_message(hass) is None


def _local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


@pytest.mark.usefixtures("morning_of_dec_14")
async def test_timed_item_already_past_is_not_current_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감 시각이 이미 지난 미완료 할일은 빠지고, 다가오는 할일이 현재 일정이 된다."""
    # Given 오늘 8시 마감(30분 일정이 이미 끝남)인 약 먹기와 오늘 10시 마감인 택배 받기를 아직 안 했다
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "약 먹기", due=_local(2026, 12, 14, 8))
    sources.add_item(TODO, "택배 받기", due=_local(2026, 12, 14, 10))

    # When 할일목록만 묶은 Custom Calendar가 갱신된다
    await given_custom_calendar(hass, [TODO])

    # Then 택배 받기가 현재 일정이다
    assert _current_message(hass) == "택배 받기"


async def test_timed_item_crossing_range_start_is_returned(hass: HomeAssistant, sources) -> None:
    """Scenario: 기간 시작 직전에 마감해 30분 일정이 기간에 걸치면 나온다."""
    # Given 11월 30일 23시 45분 마감인 할일(23:45~00:15)이 있다
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "택배 반품", due=_local(2026, 11, 30, 23, 45))

    # When 달력 화면이 12월 일정을 요청한다
    events = await _events_for(hass, *_month_range())

    # Then 기간과 겹치므로 나온다
    assert [e.summary for e in events] == ["택배 반품"]


async def test_search_word_and_range_both_apply(hass: HomeAssistant, sources) -> None:
    """Scenario: 검색어에 맞아도 기간 밖이면, 기간 안이어도 검색어에 안 맞으면 빠진다."""
    # Given 기간 밖의 GYM 등록, 기간 안의 분리수거, 기간 안의 GYM 결제가 있다
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "GYM 등록", due=date(2026, 9, 1))
    sources.add_item(TODO, "분리수거", due=date(2026, 12, 20))
    sources.add_item(TODO, "GYM 결제", due=date(2026, 12, 20))

    # When 검색어 gym으로 달력 화면이 12월 일정을 요청한다
    events = await _events_for(hass, *_month_range(), search="gym")

    # Then GYM 결제만 나온다
    assert [e.summary for e in events] == ["GYM 결제"]


async def test_calendar_view_shows_completed_items_only_within_range(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: 달력 화면은 기간 안의 완료한 할일만 ✅와 함께 보여 준다."""
    # Given 9월에 완료한 청소와 12월 10일에 완료한 분리수거가 있다
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "청소", due=date(2026, 9, 1), status="completed")
    sources.add_item(TODO, "분리수거", due=date(2026, 12, 10), status="completed")

    # When 달력 화면이 12월 일정을 요청한다
    events = await _events_for(hass, *_month_range())

    # Then 12월의 분리수거만 ✅와 함께 나온다
    assert [e.summary for e in events] == ["✅ 분리수거"]
