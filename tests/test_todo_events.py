"""Feature: 할일목록 항목을 달력 일정으로 보여 주기

  마감일이 있는 할일은 달력 일정으로 바뀐다.
  마감 '날짜'만 있으면 그날 종일 일정, 마감 '시각'이 있으면 그 시각부터 30분 일정이다.
  완료한 할일은 제목 앞에 ✅가 붙는다. 마감일이 없거나 검색어에 맞지 않으면 빠진다.
"""
from datetime import date, datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .helpers import entity_of, given_custom_calendar

TODO = "todo.chores"


async def _events_for(hass: HomeAssistant, sources, start, end, **options):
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

    events = await _events_for(hass, sources, *_month_range())

    assert [(e.summary, e.start, e.end) for e in events] == [
        ("분리수거", date(2026, 12, 20), date(2026, 12, 21))
    ]


async def test_due_time_becomes_thirty_minute_event(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감 시각이 있는 할일은 그 시각부터 30분 일정이 된다."""
    due = dt_util.as_local(datetime(2026, 12, 20, 18, 0, tzinfo=dt_util.get_default_time_zone()))
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "택배 반품", due=due, description="편의점")

    events = await _events_for(hass, sources, *_month_range())

    assert len(events) == 1
    assert events[0].start == due
    assert events[0].end == due + timedelta(minutes=30)
    assert events[0].description == "편의점"


async def test_completed_item_is_marked(hass: HomeAssistant, sources) -> None:
    """Scenario: 완료한 할일은 제목 앞에 ✅가 붙는다."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "청소", due=date(2026, 12, 10), status="completed")

    events = await _events_for(hass, sources, *_month_range())

    assert [e.summary for e in events] == ["✅ 청소"]


async def test_item_without_due_is_left_out(hass: HomeAssistant, sources) -> None:
    """Scenario: 마감일이 없는 할일은 일정으로 만들지 않는다."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "언젠가 할 일")

    events = await _events_for(hass, sources, *_month_range())

    assert events == []


async def test_search_word_filters_items(hass: HomeAssistant, sources) -> None:
    """Scenario: 검색어가 있으면 제목에 그 말이 든 할일만 나온다(대소문자 무시)."""
    sources.add_todo_list(TODO)
    sources.add_item(TODO, "GYM 등록", due=date(2026, 12, 20))
    sources.add_item(TODO, "분리수거", due=date(2026, 12, 20))

    events = await _events_for(hass, sources, *_month_range(), search="gym")

    assert [e.summary for e in events] == ["GYM 등록"]
