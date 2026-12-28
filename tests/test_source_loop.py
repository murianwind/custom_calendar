"""Feature: 이미 저장된 순환 원본은 조회하지 않기 (#32)

  설정 화면은 자기 자신으로 돌아오는 원본을 막지만, 그 검사가 생기기 전에 저장한 항목에는
  자기 자신이나 서로를 원본으로 둔 설정이 남아 있을 수 있다. 그대로 조회하면 calendar.get_events가
  자기 자신으로 끝없이 되돌아온다. 엔티티는 그런 원본을 빼고 읽으며 경고를 한 번만 남긴다.

  여기서는 가짜 서비스를 쓰지 않는다. 실제 calendar.get_events 경로를 지나야 되돌아오는 호출이 생긴다.
"""
import logging
from datetime import datetime, timedelta

import pytest
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.custom_calendar.calendar import FilteredCalendar
from custom_components.custom_calendar.const import CONF_CAL_ID, CONF_OFFSET, DOMAIN

from .helpers import given_custom_calendar

HOME = "calendar.home"
FAMILY = "calendar.family"
TRIP = "calendar.trip"
CLUB = "calendar.club"
# 되돌아오는 호출이 끝없이 쌓이기 전에 테스트를 실패시키는 한도.
LOOKUP_LIMIT = 10


class HomeCalendar(CalendarEntity):
    """순환과 무관한 보통 원본 달력. 한 시간 뒤에 '치과' 일정이 있다."""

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


def _loop_warnings(caplog) -> list[str]:
    return [
        record.getMessage() for record in caplog.records
        if record.levelno == logging.WARNING and "순환" in record.getMessage()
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
    assert len(_loop_warnings(caplog)) == 1
    assert FAMILY in _loop_warnings(caplog)[0]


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


async def test_events_behind_a_looping_source_are_left_out(hass: HomeAssistant, home, lookups) -> None:
    """Scenario: 순환 원본을 거쳐 오던 정상 원본의 일정도 함께 빠진다."""
    # Given family는 trip만, trip은 family와 집 달력을 원본으로 저장해 두었다
    await given_custom_calendar(hass, [TRIP])
    await given_custom_calendar(hass, [FAMILY, HOME], unique_id="trip")

    # When 두 달력의 일정을 읽는다
    family = await _when_events_are_requested(hass, FAMILY)
    trip = await _when_events_are_requested(hass, TRIP)

    # Then family는 비어 있고, 집 달력을 직접 고른 trip에는 일정이 나온다
    assert (family, trip) == ([], ["치과"])


async def test_saved_three_step_loop_is_not_queried(hass: HomeAssistant, home, lookups) -> None:
    """Scenario: 세 항목을 거쳐 돌아오는 순환도 끊는다."""
    # Given family → trip → club → family 로 저장해 두었다
    await given_custom_calendar(hass, [TRIP])
    await given_custom_calendar(hass, [CLUB], unique_id="trip")
    await given_custom_calendar(hass, [FAMILY], unique_id="club")
    lookups.clear()

    # When family의 일정을 읽는다
    summaries = await _when_events_are_requested(hass, FAMILY)

    # Then 순환에 든 원본은 조회하지 않아 일정이 없다
    assert summaries == []
    assert lookups == [FAMILY]
    # And 원본이 순환뿐이어도 엔티티는 사용 불가가 아니고 현재 일정만 비어 있다
    await _when_refreshed(hass)
    assert hass.states.get(FAMILY).state == "off"


async def test_loop_warning_is_logged_once(hass: HomeAssistant, home, lookups, caplog) -> None:
    """Scenario: 순환 원본 경고는 갱신과 조회를 되풀이해도 한 번만 남긴다."""
    # Given family는 자기 자신을 원본으로 저장해 두었다
    await given_custom_calendar(hass, [HOME, FAMILY])

    # When 갱신하고 일정을 읽기를 되풀이한다
    for _ in range(3):
        await _when_refreshed(hass)
        await _when_events_are_requested(hass, FAMILY)

    # Then 경고는 한 번뿐이다
    assert len(_loop_warnings(caplog)) == 1


async def test_custom_calendar_source_without_loop_is_queried(
    hass: HomeAssistant, home, lookups, caplog
) -> None:
    """Scenario: 순환이 없는 Custom Calendar 원본은 그대로 읽는다."""
    # Given trip은 집 달력을, family는 trip을 원본으로 쓴다
    await given_custom_calendar(hass, [HOME], unique_id="trip")
    await given_custom_calendar(hass, [TRIP])
    lookups.clear()

    # When family의 일정을 읽는다
    summaries = await _when_events_are_requested(hass, FAMILY)

    # Then trip을 거쳐 집 달력의 일정이 나오고 경고는 없다
    # (조회를 받은 달력은 HA가 이어서 갱신하므로 trip은 두 번 이상 불릴 수 있다)
    assert summaries == ["치과"]
    assert lookups[:2] == [FAMILY, TRIP]
    assert lookups.count(FAMILY) == 1
    assert _loop_warnings(caplog) == []


async def test_source_is_used_again_after_loop_is_removed(
    hass: HomeAssistant, home, lookups
) -> None:
    """Scenario: 상대 항목에서 순환을 풀면 family는 다시 그 원본을 읽는다."""
    # Given family는 trip을, trip은 family를 원본으로 저장해 두었다
    await given_custom_calendar(hass, [TRIP])
    trip = await given_custom_calendar(hass, [FAMILY], unique_id="trip")
    assert await _when_events_are_requested(hass, FAMILY) == []

    # When trip의 원본을 집 달력으로 바꾼다
    hass.config_entries.async_update_entry(trip, options={CONF_CAL_ID: [HOME], CONF_OFFSET: "!!"})
    await hass.async_block_till_done()

    # Then family는 다시 trip을 거쳐 집 달력의 일정을 보여 준다
    assert await _when_events_are_requested(hass, FAMILY) == ["치과"]
