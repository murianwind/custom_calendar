"""번역 파일 구조 검증 (커스텀 통합은 strings.json 대신 translations/ 를 쓴다)."""
import json
import re
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant

from custom_components.custom_calendar.const import DOMAIN

from .helpers import given_custom_calendar

COMPONENT = Path(__file__).parent.parent / "custom_components" / "custom_calendar"
TRANSLATIONS = COMPONENT / "translations"


def _load(lang):
    return json.loads((TRANSLATIONS / f"{lang}.json").read_text(encoding="utf-8"))


def _keys(node, prefix=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _keys(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip(".")


def test_english_translation_exists():
    """기본 언어(영어) 번역 파일이 있어야 한다."""
    assert (TRANSLATIONS / "en.json").is_file()


def _leaves(node, prefix=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaves(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip("."), node


def test_korean_and_english_have_same_keys():
    """한국어와 영어의 키가 서로 같아야 한다(어느 쪽이 빠졌는지 바로 보이게 따로 비교)."""
    en, ko = set(_keys(_load("en"))), set(_keys(_load("ko")))
    assert not en - ko, f"ko.json에 없는 키: {sorted(en - ko)}"
    assert not ko - en, f"en.json에 없는 키: {sorted(ko - en)}"


def test_placeholders_match_between_languages():
    """{max_days} 같은 자리표시자가 언어별로 같아야 한다."""
    en, ko = dict(_leaves(_load("en"))), dict(_leaves(_load("ko")))
    mismatched = {
        key: (sorted(re.findall(r"{(\w+)}", en[key])), sorted(re.findall(r"{(\w+)}", ko[key])))
        for key in en.keys() & ko.keys()
        if set(re.findall(r"{(\w+)}", en[key])) != set(re.findall(r"{(\w+)}", ko[key]))
    }
    assert not mismatched, f"자리표시자 불일치: {mismatched}"


def test_strings_json_is_not_used():
    """커스텀 통합은 strings.json 을 쓰지 않는다."""
    assert not (COMPONENT / "strings.json").exists()


# ---- 설정 화면의 입력란마다 라벨이 있어야 한다 ----
HOME = "calendar.home"


def _field_names(result):
    """폼 결과의 입력란 이름 목록."""
    return {str(marker) for marker in result["data_schema"].schema}


@pytest.mark.parametrize("lang", ["en", "ko"])
async def test_every_initial_setup_field_has_a_label(hass: HomeAssistant, lang) -> None:
    """Scenario Outline: 처음 설정 화면의 모든 입력란에 라벨이 있다(없으면 내부 키 이름이 그대로 보인다)."""
    # When 처음 설정 화면을 연다
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})

    # Then 화면에 나오는 모든 입력란이 번역 파일의 라벨 목록에 있다
    labels = _load(lang)["config"]["step"]["user"]["data"]
    missing = _field_names(result) - set(labels)
    assert not missing, f"{lang}.json 처음 설정 화면에 라벨이 없는 입력란: {sorted(missing)}"


@pytest.mark.parametrize("lang", ["en", "ko"])
async def test_every_options_field_has_a_label(hass: HomeAssistant, sources, lang) -> None:
    """Scenario Outline: 구성 화면의 모든 입력란에 라벨이 있다."""
    # Given 집 달력을 묶은 Custom Calendar가 있다
    sources.add_calendar(HOME)
    entry = await given_custom_calendar(hass, [HOME])

    # When 구성 화면을 연다
    result = await hass.config_entries.options.async_init(entry.entry_id)

    # Then 화면에 나오는 모든 입력란이 번역 파일의 라벨 목록에 있다
    labels = _load(lang)["options"]["step"]["init"]["data"]
    missing = _field_names(result) - set(labels)
    assert not missing, f"{lang}.json 구성 화면에 라벨이 없는 입력란: {sorted(missing)}"


@pytest.mark.parametrize("lang", ["en", "ko"])
def test_every_flow_error_has_a_message(lang):
    """Given 설정 흐름이 폼 오류로 돌려주는 키(ERROR_*)
    When 번역 파일의 오류 문구를 읽으면
    Then 처음 설정 화면에 모든 키의 문구가 있다(없으면 화면에 키 이름이 그대로 보인다).
    And 구성 화면은 고유 ID를 묻지 않으므로 그 오류를 뺀 나머지 문구가 있다."""
    from custom_components.custom_calendar import config_flow

    errors = {value for name, value in vars(config_flow).items() if name.startswith("ERROR_")}
    data = _load(lang)
    assert not errors - set(data["config"]["error"]), lang
    assert not errors - {config_flow.ERROR_UNIQUE_ID_TAKEN} - set(data["options"]["error"]), lang
