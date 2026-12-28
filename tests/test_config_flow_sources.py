"""Feature: 설정 화면의 원본·검색어·고유 ID 검사

  구성 화면에서 검색어를 지우면 '모든 항목'으로 돌아가야 한다. HA 화면은 비운 선택 입력란의
  키를 빼고 보내므로, 이전 값을 기본값(default)으로 두면 지운 값이 되살아난다(#22).

  Custom Calendar가 만든 달력(자기 자신 포함)은 원본으로 쓸 수 없다. 자기 자신이나 서로를 원본으로
  두면 조회가 끝없이 반복되므로(#23), 원본 선택기 목록에서 모두 빼고 제출해도 받지 않는다.

  고유 ID는 slugify해서 엔티티 ID(calendar.<고유 ID>)가 된다. 표기만 다른 고유 ID
  (company_trip과 Company Trip)나 이미 있는 엔티티 ID와 겹치는 고유 ID는 받지 않는다(#26).
"""
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from custom_components.custom_calendar.const import (
    CONF_CAL_ID,
    CONF_OFFSET,
    CONF_SEARCH,
    CONF_UNIQUE_ID,
    DOMAIN,
)

from .helpers import given_custom_calendar, serialize_like_frontend

HOME = "calendar.home"
FAMILY = "calendar.family"
TRIP = "calendar.trip"
UNIQUE_ID_ERROR = {CONF_UNIQUE_ID: "unique_id_taken"}


def _marker(result, key):
    for marker in result["data_schema"].schema:
        if marker == key:
            return marker
    raise AssertionError(f"폼에 {key} 입력란이 없습니다")


def _suggested(result, key):
    return (_marker(result, key).description or {}).get("suggested_value")


async def _open_options(hass, entry):
    return await hass.config_entries.options.async_init(entry.entry_id)


async def _submit_options(hass, entry, user_input):
    result = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
    # 저장되면 항목이 다시 불러와진다. 끝날 때까지 기다려야 남은 타이머 없이 테스트가 끝난다.
    await hass.async_block_till_done()
    return result


async def _submit_initial(hass, cal_ids, unique_id, name="new"):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CAL_ID: cal_ids, "name": name, CONF_UNIQUE_ID: unique_id, CONF_OFFSET: "!!"},
    )


# ---- #22 검색어를 지우면 '모든 항목'으로 돌아간다 ----

async def test_options_prefill_search_without_default(hass: HomeAssistant, sources) -> None:
    """Scenario: 구성 화면은 이전 검색어를 미리 채우되, 지우면 되살아나는 기본값으로 두지 않는다."""
    # Given 검색어 '회의'로 설정한 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME], search="회의")

    # When 구성 화면을 연다
    result = await _open_options(hass, entry)

    # Then 검색어 입력란에 '회의'가 미리 채워지고, 기본값은 없다
    assert _suggested(result, CONF_SEARCH) == "회의"
    assert not callable(_marker(result, CONF_SEARCH).default)
    serialize_like_frontend(result["data_schema"])


async def test_options_save_empty_search_when_field_is_cleared(hass: HomeAssistant, sources) -> None:
    """Scenario: 검색어 입력란을 비워(키 없이) 제출하면 빈 검색어가 저장돼 모든 항목이 보인다."""
    # Given 검색어 '회의'로 설정한 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME], search="회의")

    # When 구성 화면에서 검색어를 지우고(키를 빼고) 제출한다
    result = await _submit_options(hass, entry, {CONF_CAL_ID: [HOME], CONF_OFFSET: "!!"})

    # Then 빈 검색어가 저장되고, 다음에 구성 화면을 열어도 옛 검색어가 되살아나지 않는다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SEARCH] == ""
    reopened = await _open_options(hass, entry)
    assert _suggested(reopened, CONF_SEARCH) == ""


async def test_options_cleared_offset_shows_error_instead_of_keeping_old_value(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: 오프셋 입력란을 비워 제출하면 이전 값으로 조용히 되돌리지 않고 오류를 보여 준다."""
    # Given 오프셋 '##'로 설정한 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME], offset="##")

    # When 구성 화면을 열면 '##'가 미리 채워져 있고, 지우고(키를 빼고) 제출하면
    result = await _open_options(hass, entry)
    assert _suggested(result, CONF_OFFSET) == "##"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CAL_ID: [HOME]}
    )

    # Then 오프셋 오류를 보여 주고 저장하지 않는다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_OFFSET: "offset_blank"}
    assert CONF_OFFSET not in entry.options


# ---- Custom Calendar 달력은 원본으로 고를 수 없다 ----

def _excluded(result) -> set[str]:
    selector = result["data_schema"].schema[_marker(result, CONF_CAL_ID)]
    return set(selector.config["exclude_entities"])


async def test_initial_selector_excludes_custom_calendars(hass: HomeAssistant, sources) -> None:
    """Scenario: 처음 설정의 원본 목록에 Custom Calendar 달력은 나오지 않는다."""
    # Given 집 달력을 묶은 Custom Calendar(family)가 있다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME])

    # When 처음 설정 화면을 연다
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})

    # Then family는 빠지고 집 달력은 남는다
    assert _excluded(result) == {FAMILY}
    serialize_like_frontend(result["data_schema"])


async def test_options_selector_excludes_every_custom_calendar(hass: HomeAssistant, sources) -> None:
    """Scenario: 구성 화면의 원본 목록에는 자기 자신도 다른 Custom Calendar도 나오지 않는다."""
    # Given family와 trip이 있다
    sources.add_calendar(HOME)
    family = await given_custom_calendar(hass, [HOME])
    await given_custom_calendar(hass, [HOME], unique_id="trip")

    # When family의 구성 화면을 연다
    result = await _open_options(hass, family)

    # Then 둘 다 빠지고 집 달력은 남는다
    assert _excluded(result) == {FAMILY, TRIP}


async def test_initial_setup_rejects_custom_calendar_source(hass: HomeAssistant, sources) -> None:
    """Scenario: 처음 설정에서 Custom Calendar 달력을 원본으로 제출하면 받지 않는다."""
    # Given trip이 있다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME], unique_id="trip")

    # When trip을 원본으로 제출하면 Then 원본 선택기가 제외한 엔티티라 거절된다
    with pytest.raises(InvalidData):
        await _submit_initial(hass, [TRIP], "newcal")
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


@pytest.mark.parametrize("custom_source", [FAMILY, TRIP])
async def test_options_reject_custom_calendar_source(
    hass: HomeAssistant, sources, custom_source
) -> None:
    """Scenario: 구성 화면에서 자기 자신이나 다른 Custom Calendar를 원본으로 제출하면 저장하지 않는다."""
    # Given family와 trip이 있다
    sources.add_calendar(HOME)
    family = await given_custom_calendar(hass, [HOME])
    await given_custom_calendar(hass, [HOME], unique_id="trip")

    # When family의 원본에 Custom Calendar 달력을 넣어 제출하면
    result = await _open_options(hass, family)
    # Then 원본 선택기가 제외한 엔티티라 거절되고 저장하지 않는다
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_CAL_ID: [HOME, custom_source], CONF_OFFSET: "!!"}
        )
    assert CONF_CAL_ID not in family.options


async def test_options_drop_saved_custom_sources_from_prefilled_value(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: Custom Calendar를 원본으로 저장한 예전 항목은 그 원본을 뺀 채로 채워, 그대로 저장할 수 있다."""
    # Given family의 원본이 [집 달력, 자기 자신, trip]으로 저장돼 있다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME], unique_id="trip")
    family = await given_custom_calendar(hass, [HOME, FAMILY, TRIP])

    # When 구성 화면을 열고 채워진 원본 그대로 제출하면
    result = await _open_options(hass, family)
    prefilled = _marker(result, CONF_CAL_ID).default()
    assert prefilled == [HOME]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CAL_ID: prefilled, CONF_OFFSET: "!!"}
    )
    await hass.async_block_till_done()

    # Then 집 달력만 원본으로 저장된다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert family.options[CONF_CAL_ID] == [HOME]


async def test_options_with_only_custom_sources_ask_for_a_new_source(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: 원본이 Custom Calendar뿐이던 예전 항목은 원본을 미리 채우지 않고, 새로 고른 원본으로 저장한다."""
    # Given family의 원본이 trip뿐이다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME], unique_id="trip")
    family = await given_custom_calendar(hass, [TRIP])

    # When 구성 화면을 열면
    result = await _open_options(hass, family)

    # Then 원본 입력란은 빈 기본값 없이 필수로 남는다
    assert not callable(_marker(result, CONF_CAL_ID).default)
    serialize_like_frontend(result["data_schema"])

    # When 화면에서 집 달력을 골라 제출하면
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CAL_ID: [HOME], CONF_OFFSET: "!!"}
    )
    await hass.async_block_till_done()

    # Then 집 달력만 원본으로 저장된다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert family.options[CONF_CAL_ID] == [HOME]


# ---- #26 표기만 다른 고유 ID ----

async def test_initial_setup_rejects_unique_id_with_same_entity_id(
    hass: HomeAssistant, sources
) -> None:
    """Scenario: 이미 company_trip이 있으면 'Company Trip'은 같은 엔티티 ID가 되므로 받지 않는다."""
    # Given 설정 화면으로 고유 ID company_trip인 Custom Calendar를 만들었다
    sources.add_calendar(HOME)
    first = await _submit_initial(hass, [HOME], "company_trip", name="trip")
    assert first["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    # When 고유 ID 'Company Trip'으로 처음 설정을 제출하면
    result = await _submit_initial(hass, [HOME], "Company Trip")

    # Then 고유 ID 입력란에 오류를 보여 주고, 기존 항목의 고유 ID는 그대로다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == UNIQUE_ID_ERROR
    entries = hass.config_entries.async_entries(DOMAIN)
    assert [e.data[CONF_UNIQUE_ID] for e in entries] == ["company_trip"]


async def test_initial_setup_rejects_unique_id_of_existing_entity(hass: HomeAssistant, sources) -> None:
    """Scenario: 다른 통합이 이미 쓰는 엔티티 ID가 되는 고유 ID는 받지 않는다."""
    # Given 집 달력(calendar.home)이 있다
    sources.add_calendar(HOME)

    # When 고유 ID home으로 처음 설정을 제출하면
    result = await _submit_initial(hass, [HOME], "home")

    # Then 고유 ID 입력란에 오류를 보여 준다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == UNIQUE_ID_ERROR


async def test_initial_setup_accepts_new_unique_id(hass: HomeAssistant, sources) -> None:
    """Scenario: 겹치지 않는 고유 ID는 받고, 입력한 그대로 저장한다."""
    sources.add_calendar(HOME)
    result = await _submit_initial(hass, [HOME], "Company Trip")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_UNIQUE_ID] == "Company Trip"
