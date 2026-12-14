"""Feature: 원본 지정 값(cal_id)을 항상 목록으로 다루기

  1.0.x는 원본 하나를 문자열로, 이후 버전은 여러 개를 목록으로 저장한다.
  어느 형태로 저장돼 있어도 같은 목록으로 읽혀야 한다.
"""
import pytest

from custom_components.custom_calendar.const import as_cal_id_list


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (None, []),
        ("calendar.home", ["calendar.home"]),
        (["calendar.home", "todo.shopping"], ["calendar.home", "todo.shopping"]),
        (("calendar.home",), ["calendar.home"]),
        ([], []),
    ],
    ids=["값 없음", "1.0.x 문자열", "목록", "튜플", "빈 목록"],
)
def test_stored_cal_id_is_read_as_list(stored, expected) -> None:
    """Scenario Outline: 저장된 형태와 관계없이 목록으로 읽힌다."""
    # Given 설정에 cal_id가 <stored> 형태로 저장돼 있다
    # When 원본 목록으로 읽는다
    result = as_cal_id_list(stored)
    # Then <expected> 목록이 된다
    assert result == expected
