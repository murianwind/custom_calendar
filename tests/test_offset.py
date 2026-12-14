"""Feature: 일정 제목의 오프셋 표시로 미리 알림 시점 판단

  제목에 오프셋 문자(기본 "!!")와 분을 적으면(예: "회의 !!30"),
  시작 30분 전부터 offset_reached가 켜진다.
  예전에 빈 오프셋 문자로 저장된 설정은 오프셋 검사를 하지 않는다.
"""
from datetime import date, datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .helpers import entity_of, given_custom_calendar



@pytest.fixture
async def entity(hass: HomeAssistant, sources, freezer):
    """Given 오프셋 문자가 "!!"인 Custom Calendar가 있고 지금은 12월 14일 오전 9시다."""
    freezer.move_to(datetime(2026, 12, 14, 9, 0, tzinfo=dt_util.get_default_time_zone()))
    sources.add_calendar("calendar.home")
    await given_custom_calendar(hass, ["calendar.home"])
    return entity_of(hass)


@pytest.mark.parametrize(
    ("summary", "minutes_until_start", "expected"),
    [
        ("회의 !!30", 30, True),    # 경계: 정확히 30분 전
        ("회의 !!30", 31, False),   # 경계 바로 밖: 31분 전
        ("회의 !!30", 0, True),     # 시작 시각
        ("회의", 10, False),        # 오프셋 표시 없음
        ("회의 !!", 10, False),     # 표시만 있고 분 없음
        ("회의 !!1h", 10, False),   # 숫자 1만 읽혀 1분 → 10분 전은 아직
        ("회의 !!99999999999999", 10, False),  # 표현할 수 없을 만큼 큰 분
        ("회의 !!²", 10, False),    # 숫자처럼 보이지만 int()가 못 읽는 문자
        ("회의 !!３０", 30, True),  # 전각 숫자도 10진수로 읽음
        ("회의 !!" + "9" * 5000, 10, False),  # int()가 거부하는 긴 자릿수
    ],
    ids=["정확히 30분 전", "31분 전", "시작 시각", "표시 없음", "분 없음", "숫자 뒤 문자",
         "너무 큰 분", "위첨자 숫자", "전각 숫자", "아주 긴 자릿수"],
)
async def test_offset_reached_by_minutes_before_start(
    entity, summary, minutes_until_start, expected
) -> None:
    """Scenario Outline: 시작까지 남은 시간이 오프셋 이하이면 알림 시점이다."""
    # Given 일정이 <minutes_until_start>분 뒤 시작한다
    start = dt_util.now() + timedelta(minutes=minutes_until_start)
    # When 알림 시점인지 판단한다
    # Then 결과는 <expected>다
    assert entity._check_offset(summary, start) is expected


async def test_all_day_offset_counts_from_local_midnight(entity) -> None:
    """Scenario: 종일 일정은 그날 0시를 시작으로 보고 오프셋을 잰다."""
    # Given 내일 종일 일정이다
    tomorrow = date(2026, 12, 15)
    # When / Then 내일 0시까지 900분(15시간)이 남아 900분 오프셋이면 알림 시점이다
    assert entity._check_offset("생일 !!900", tomorrow) is True
    # And 오프셋이 899분이면 아직이다
    assert entity._check_offset("생일 !!899", tomorrow) is False


async def test_offset_reaching_before_earliest_date_is_not_reached(entity) -> None:
    """Scenario: 시작에서 오프셋을 빼면 표현할 수 있는 가장 이른 날짜보다 앞이면 알림 시점이 아니다."""
    # Given 1년 1월 1일 종일 일정에 큰 오프셋이 붙어 있다
    # When / Then 오류 없이 알림 시점이 아니다
    assert entity._check_offset("기념일 !!1000000", date(1, 1, 1)) is False


@pytest.mark.parametrize("offset_char", ["", "  "], ids=["빈 값", "공백만"])
async def test_blank_offset_char_skips_offset_check(
    hass: HomeAssistant, sources, freezer, offset_char
) -> None:
    """Scenario Outline: 비었거나 공백뿐인 오프셋 문자로 저장된 설정은 오프셋 검사를 하지 않는다."""
    # Given 오프셋 문자가 <offset_char>로 저장된 Custom Calendar가 있다
    freezer.move_to(datetime(2026, 12, 14, 9, 0, tzinfo=dt_util.get_default_time_zone()))
    sources.add_calendar("calendar.home")
    await given_custom_calendar(hass, ["calendar.home"], offset=offset_char)
    entity = entity_of(hass)

    # When 10분 뒤 시작하는 "회의  30" 일정의 알림 시점을 판단한다
    start = dt_util.now() + timedelta(minutes=10)

    # Then 알림 시점이 아니다
    assert entity._check_offset("회의  30", start) is False
