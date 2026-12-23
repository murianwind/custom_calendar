"""Feature: 설정 화면 (처음 설정과 구성)

  설정 화면은 HA가 폼을 화면으로 보내는 변환을 통과해야 열린다.
  통과하지 못하면 사용자는 "구성 플로를 로드할 수 없음: 500" 오류를 본다.

  오프셋 구분자(기본 "!!")는 일정 제목에서 미리 알림 분을 찾는 표시다.
  빈 문자열이나 공백뿐이면 거의 모든 제목에 들어 있는 것으로 보여 오프셋 검사가
  엉뚱하게 동작하므로, 처음 설정과 구성 화면 모두에서 공백 아닌 글자가 있어야 받는다.
  받지 않을 때는 화면에 오류 문구를 보여 주고 입력한 값은 그대로 둔다.
"""
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.custom_calendar.const import CONF_CAL_ID, CONF_OFFSET, DOMAIN

from .helpers import given_custom_calendar, serialize_like_frontend

HOME = "calendar.home"
OFFSET_ERROR = {CONF_OFFSET: "offset_blank"}


async def _when_user_submits(hass: HomeAssistant, offset: str):
    """When 처음 설정 화면에서 오프셋 구분자를 offset으로 입력해 제출한다."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CAL_ID: [HOME], "name": "family", "unique_id": "family", CONF_OFFSET: offset},
    )


def _suggested(result, key):
    """폼 결과에서 key 입력란에 미리 채워 둘 값을 꺼낸다."""
    for marker in result["data_schema"].schema:
        if marker == key:
            return (marker.description or {}).get("suggested_value")
    raise AssertionError(f"폼에 {key} 입력란이 없습니다")


async def test_initial_setup_form_can_be_sent_to_the_frontend(hass: HomeAssistant) -> None:
    """Scenario: 처음 설정 화면이 화면용 변환을 통과한다."""
    # When 처음 설정 화면을 연다
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})

    # Then 폼이 열리고, 화면으로 보낼 수 있는 형태로 변환된다
    assert result["type"] is FlowResultType.FORM
    fields = serialize_like_frontend(result["data_schema"])
    assert {field["name"] for field in fields} >= {CONF_CAL_ID, "name", "unique_id", CONF_OFFSET}


async def test_options_form_can_be_sent_to_the_frontend(hass: HomeAssistant, sources) -> None:
    """Scenario: 구성 화면이 화면용 변환을 통과한다."""
    # Given 집 달력을 묶은 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME])

    # When 구성 화면을 연다
    result = await hass.config_entries.options.async_init(entry.entry_id)

    # Then 폼이 열리고, 화면으로 보낼 수 있는 형태로 변환된다
    assert result["type"] is FlowResultType.FORM
    fields = serialize_like_frontend(result["data_schema"])
    assert {field["name"] for field in fields} >= {CONF_CAL_ID, CONF_OFFSET}


@pytest.mark.parametrize("offset", ["", "   "], ids=["빈 값", "공백만"])
async def test_initial_setup_shows_error_for_blank_offset(
    hass: HomeAssistant, sources, offset
) -> None:
    """Scenario Outline: 처음 설정에서 비었거나 공백뿐인 오프셋 구분자는 오류 문구와 함께 다시 묻는다."""
    # Given 집 달력이 있다
    sources.add_calendar(HOME)

    # When 그런 오프셋 구분자로 제출하면
    result = await _when_user_submits(hass, offset)

    # Then 항목을 만들지 않고 오프셋 오류를 보여 주며, 입력한 이름은 그대로 둔다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == OFFSET_ERROR
    assert _suggested(result, "name") == "family"
    # And 오류가 있는 폼도 화면으로 보낼 수 있다
    serialize_like_frontend(result["data_schema"])


async def test_initial_setup_can_be_completed_after_fixing_offset(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: 오류 문구를 본 뒤 오프셋을 고쳐 다시 제출하면 항목이 만들어진다."""
    # Given 집 달력이 있고, 빈 오프셋으로 한 번 제출해 오류를 받았다
    sources.add_calendar(HOME)
    first = await _when_user_submits(hass, "")
    assert first["errors"] == OFFSET_ERROR

    # When 같은 화면에서 오프셋을 고쳐 다시 제출한다
    result = await hass.config_entries.flow.async_configure(
        first["flow_id"],
        {CONF_CAL_ID: [HOME], "name": "family", "unique_id": "family", CONF_OFFSET: "!!"},
    )

    # Then 항목이 만들어진다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OFFSET] == "!!"


@pytest.mark.parametrize("offset", ["#", " !! "], ids=["1자", "앞뒤 공백 포함"])
async def test_initial_setup_accepts_offset_with_visible_character(
    hass: HomeAssistant, sources, offset
) -> None:
    """Scenario Outline: 처음 설정에서 공백 아닌 글자가 있는 오프셋 구분자는 그대로 받는다."""
    # Given 집 달력이 있다
    sources.add_calendar(HOME)

    # When 그런 오프셋 구분자로 제출한다
    result = await _when_user_submits(hass, offset)

    # Then 입력한 그대로 항목이 만들어진다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OFFSET] == offset


@pytest.mark.parametrize("offset", ["", "   "], ids=["빈 값", "공백만"])
async def test_options_show_error_for_blank_offset(hass: HomeAssistant, sources, offset) -> None:
    """Scenario Outline: 구성 화면에서도 비었거나 공백뿐인 오프셋 구분자는 오류 문구와 함께 다시 묻는다."""
    # Given 집 달력을 묶은 Custom Calendar가 있다
    sources.add_calendar(HOME)
    sources.add_calendar("calendar.work")
    entry = await given_custom_calendar(hass, [HOME])

    # When 구성 화면에서 원본을 바꾸고 그런 오프셋 구분자로 제출하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CAL_ID: [HOME, "calendar.work"], CONF_OFFSET: offset}
    )

    # Then 설정을 저장하지 않고 오프셋 오류를 보여 주며, 고른 원본은 그대로 둔다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == OFFSET_ERROR
    assert _suggested(result, CONF_CAL_ID) == [HOME, "calendar.work"]
    # And 오류가 있는 폼도 화면으로 보낼 수 있다
    serialize_like_frontend(result["data_schema"])
    assert CONF_OFFSET not in entry.options


async def test_options_can_be_saved_after_fixing_offset(hass: HomeAssistant, sources) -> None:
    """Scenario: 구성 화면에서 오류 문구를 본 뒤 오프셋을 고쳐 다시 제출하면 설정이 저장된다."""
    # Given 집 달력을 묶은 Custom Calendar가 있고, 구성 화면에서 빈 오프셋으로 한 번 제출해 오류를 받았다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME])
    first = await hass.config_entries.options.async_init(entry.entry_id)
    first = await hass.config_entries.options.async_configure(
        first["flow_id"], {CONF_CAL_ID: [HOME], CONF_OFFSET: ""}
    )
    assert first["errors"] == OFFSET_ERROR

    # When 같은 화면에서 오프셋을 고쳐 다시 제출한다
    result = await hass.config_entries.options.async_configure(
        first["flow_id"], {CONF_CAL_ID: [HOME], CONF_OFFSET: "#"}
    )
    # 저장하면 항목을 다시 불러온다. 끝나기 전에 테스트가 끝나면 남은 타이머로 teardown 이 실패한다.
    await hass.async_block_till_done()

    # Then 설정이 저장된다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_OFFSET] == "#"


async def test_initial_setup_aborts_when_unique_id_is_already_used(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: 이미 쓰는 고유 ID로는 유효한 오프셋이어도 항목을 또 만들지 않는다."""
    # Given 고유 ID가 family인 Custom Calendar를 설정 화면으로 이미 만들어 두었다
    # (실제 사용자 항목처럼 고유 ID가 항목에 등록되도록 설정 흐름을 거친다)
    sources.add_calendar(HOME)
    first = await _when_user_submits(hass, "!!")
    assert first["type"] is FlowResultType.CREATE_ENTRY

    # When 같은 고유 ID와 유효한 오프셋으로 처음 설정을 다시 제출하면
    result = await _when_user_submits(hass, "!!")

    # Then 중복이라서 중단된다
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
