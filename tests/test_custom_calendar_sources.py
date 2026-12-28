"""Feature: Custom Calendar 달력은 원본으로 읽지 않기 (#32)

  설정 화면은 Custom Calendar가 만든 달력을 원본으로 받지 않지만, 예전에 저장한 항목에는 자기 자신이나
  다른 Custom Calendar가 원본으로 남아 있을 수 있다. 그대로 조회하면 calendar.get_events가 자기
  자신으로 끝없이 되돌아올 수 있다. 엔티티는 그런 원본을 모두 빼고 읽으며 경고를 한 번만 남긴다.

  여기서는 가짜 서비스를 쓰지 않는다. 실제 calendar.get_events 경로를 지나야 되돌아오는 호출이 생긴다.
"""
import logging
from datetime import datetime, timedelta

import pytest
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.custom_calendar.calendar import FilteredCalendar
from custom_components.custom_calendar.const import DOMAIN

from .helpers import given_custom_calendar

HOME = "calendar.home"
FAMILY = "calendar.family"
TRIP = "calendar.trip"
HOLIDAY = "calendar.holiday"
# 되돌아오는 호출이 끝없이 쌓이기 전에 테스트를 실패시키는 한도.
LOOKUP_LIMIT = 10


class HomeCalendar(CalendarEntity):
    """Custom Calendar가 아닌 보통 원본 달력. 한 시간 뒤에 '치과' 일정이 있다."""

    entity_id = HOME
    _attr_name = "Home"
    _attr_unique_id = "home"

    @property
    def event(self) -> CalendarEvent | None:
        return self._dentist()

    def _dentist(self) -> CalendarEvent:
        start = dt_util.now().replace(microsecond=0) + timedelta(hours=1)
        return CalendarEvent(summary="치과", start=start, end=start + timedelta(hours=1))

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [self._dentist()]


@pytest.fixture
async def home(hass: HomeAssistant):
    """실제 calendar 통합에 보통 원본 달력 하나를 올린다."""
    assert await async_setup_component(hass, "calendar", {})
    assert await async_setup_component(hass, "todo", {})
    entity = HomeCalendar()
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    await hass.async_block_till_done()
    yield
    # 실제 달력 엔티티는 일정 시작 시각에 타이머를 걸어 둔다. 남지 않게 모두 내린다.
    for entry in hass.config_entries.async_entries(DOMAIN):
        await hass.config_entries.async_unload(entry.entry_id)
    await entity.async_remove()
    await hass.async_block_till_done()


@pytest.fixture
def lookups(monkeypatch) -> list[str]:
    """Custom Calendar가 조회를 받은 순서. 한도를 넘으면 되돌아오는 호출로 보고 실패시킨다."""
    calls: list[str] = []
    original = FilteredCalendar.async_get_events

    async def recording(self, hass, start_date, end_date):
        calls.append(self.entity_id)
        assert len(calls) <= LOOKUP_LIMIT, "자기 자신을 계속 다시 조회합니다"
        return await original(self, hass, start_date, end_date)

    monkeypatch.setattr(FilteredCalendar, "async_get_events", recording)
    return calls


async def _when_events_are_requested(hass: HomeAssistant, entity_id: str) -> list[str]:
    """When 실제 calendar.get_events 서비스로 entity_id의 일정을 읽는다. 일정 제목을 돌려준다."""
    start = dt_util.now()
    response = await hass.services.async_call(
        "calendar", "get_events",
        {"start_date_time": start.isoformat(), "end_date_time": (start + timedelta(days=1)).isoformat()},
        target={"entity_id": [entity_id]}, blocking=True, return_response=True,
    )
    return [event["summary"] for event in response[entity_id]["events"]]


async def _when_refreshed(hass: HomeAssistant) -> None:
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()


def _blocked_warnings(caplog) -> list[str]:
    return [
        record.getMessage() for record in caplog.records
        if record.levelno == logging.WARNING and "원본으로 쓸 수 없어" in record.getMessage()
    ]


async def test_saved_self_source_is_not_queried(hass: HomeAssistant, home, lookups, caplog) -> None:
    """Scenario: 자기 자신을 원본으로 저장한 항목은 자기 자신을 빼고 읽는다."""
    # Given family는 집 달력과 자기 자신을 원본으로 저장해 두었다
    await given_custom_calendar(hass, [HOME, FAMILY])
    lookups.clear()

    # When family의 일정을 읽는다
    summaries = await _when_events_are_requested(hass, FAMILY)

    # Then 집 달력의 일정이 한 번씩 나오고, family는 자기 자신을 다시 조회하지 않는다
    assert summaries == ["치과"]
    assert lookups == [FAMILY]
    # And 현재 일정도 집 달력의 일정이며, 경고는 어느 원본인지 알려 준다
    await _when_refreshed(hass)
    assert hass.states.get(FAMILY).attributes["message"] == "치과"
    assert len(_blocked_warnings(caplog)) == 1
    assert FAMILY in _blocked_warnings(caplog)[0]


async def test_saved_custom_calendar_source_is_not_queried(
    hass: HomeAssistant, home, lookups, caplog
) -> None:
    """Scenario: 순환이 아니어도 다른 Custom Calendar 원본은 읽지 않는다."""
    # Given trip은 집 달력을, family는 trip만 원본으로 저장해 두었다
    await given_custom_calendar(hass, [HOME], unique_id="trip")
    await given_custom_calendar(hass, [TRIP])
    lookups.clear()

    # When family의 일정을 읽는다
    summaries = await _when_events_are_requested(hass, FAMILY)

    # Then family는 비어 있고 trip을 조회하지 않으며, 경고를 남긴다
    assert summaries == []
    assert lookups == [FAMILY]
    assert len(_blocked_warnings(caplog)) == 1
    assert TRIP in _blocked_warnings(caplog)[0]
    # And 원본이 모두 그런 달력이어도 엔티티는 사용 불가가 아니고 현재 일정만 비어 있다
    await _when_refreshed(hass)
    assert hass.states.get(FAMILY).state == "off"
    # And trip 자신은 그대로 집 달력의 일정을 보여 준다
    assert await _when_events_are_requested(hass, TRIP) == ["치과"]


async def test_saved_mutual_sources_are_not_queried(hass: HomeAssistant, home, lookups) -> None:
    """Scenario: 서로를 원본으로 저장한 두 항목은 상대를 빼고 읽는다."""
    # Given family와 trip은 서로를, 그리고 집 달력을 원본으로 저장해 두었다
    await given_custom_calendar(hass, [HOME, TRIP])
    await given_custom_calendar(hass, [HOME, FAMILY], unique_id="trip")
    lookups.clear()

    # When 두 달력의 일정을 읽는다
    family = await _when_events_are_requested(hass, FAMILY)
    trip = await _when_events_are_requested(hass, TRIP)

    # Then 각자 집 달력의 일정만 나오고, 상대를 조회하지 않는다
    assert (family, trip) == (["치과"], ["치과"])
    assert lookups == [FAMILY, TRIP]


async def test_renamed_custom_calendar_is_not_queried(hass: HomeAssistant, home, lookups) -> None:
    """Scenario: 엔티티 ID를 바꿔 원본 자리에 들어온 Custom Calendar도 읽지 않는다."""
    # Given family는 아직 없는 calendar.holiday를 원본으로 저장해 두었고, trip이 있다
    await given_custom_calendar(hass, [HOME, HOLIDAY])
    await given_custom_calendar(hass, [HOME], unique_id="trip")

    # When trip의 엔티티 ID를 calendar.holiday로 바꾼 뒤 family의 일정을 읽는다
    er.async_get(hass).async_update_entity(TRIP, new_entity_id=HOLIDAY)
    await hass.async_block_till_done()
    lookups.clear()
    summaries = await _when_events_are_requested(hass, FAMILY)

    # Then 집 달력의 일정만 나오고, 이름을 바꾼 달력은 조회하지 않는다
    assert summaries == ["치과"]
    assert lookups == [FAMILY]


async def test_blocked_source_warning_is_logged_once(
    hass: HomeAssistant, home, lookups, caplog
) -> None:
    """Scenario: 경고는 갱신과 조회를 되풀이해도 한 번만 남긴다."""
    # Given family는 자기 자신을 원본으로 저장해 두었다
    await given_custom_calendar(hass, [HOME, FAMILY])

    # When 갱신하고 일정을 읽기를 되풀이한다
    for _ in range(3):
        await _when_refreshed(hass)
        await _when_events_are_requested(hass, FAMILY)

    # Then 경고는 한 번뿐이다
    assert len(_blocked_warnings(caplog)) == 1
