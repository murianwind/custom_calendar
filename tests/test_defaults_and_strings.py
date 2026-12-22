"""Feature: 기본값과 화면 문구는 한 곳에서 정한다

  조회 기간(30일)과 오프셋 구분자("!!") 기본값은 const.py 한 곳에만 둔다.
  여러 곳에 따로 적으면 한쪽만 바꿨을 때 설정 화면의 기본값과 실제 동작이 달라진다(#27).

  refresh 서비스의 이름과 설명은 번역 파일에서 언어별로 보여 준다(#24).
  번역 파일의 오류 문구는 설정 흐름이 실제로 돌려주는 오류만 둔다(#25).
"""
import json
import re
from pathlib import Path

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from custom_components.custom_calendar import config_flow
from custom_components.custom_calendar.const import (
    CONF_DAYS,
    CONF_OFFSET,
    DEFAULT_DAYS,
    DEFAULT_OFFSET,
    DOMAIN,
)

from .helpers import entity_of, given_custom_calendar

COMPONENT = Path(__file__).parent.parent / "custom_components" / "custom_calendar"
HOME = "calendar.home"


def _default_of(result, key):
    for marker in result["data_schema"].schema:
        if marker == key:
            return marker.default()
    raise AssertionError(f"폼에 {key} 입력란이 없습니다")


# ---- #27 기본값 ----

async def test_initial_setup_form_shows_shared_defaults(hass: HomeAssistant) -> None:
    """Scenario: 처음 설정 화면의 기본값은 const.py의 기본값이다."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert _default_of(result, CONF_OFFSET) == DEFAULT_OFFSET
    assert _default_of(result, CONF_DAYS) == DEFAULT_DAYS


async def test_calendar_without_saved_values_uses_shared_defaults(hass: HomeAssistant, sources) -> None:
    """Scenario: 오프셋·기간이 저장되지 않은 예전 항목은 const.py의 기본값으로 동작한다."""
    # Given 오프셋과 기간 없이 저장된 Custom Calendar가 있다
    sources.add_calendar(HOME)
    await given_custom_calendar(hass, [HOME])

    # Then 엔티티는 같은 기본값을 쓴다
    entity = entity_of(hass)
    assert entity._offset_char == DEFAULT_OFFSET
    assert entity._days == DEFAULT_DAYS


@pytest.mark.parametrize("name", ["calendar.py", "config_flow.py"])
def test_default_values_are_not_repeated_as_literals(name):
    """Given 엔티티와 설정 화면 코드
    When 기본값을 쓰는 곳을 보면
    Then "!!"나 기간 30을 직접 적지 않고 const.py의 이름을 쓴다."""
    code = (COMPONENT / name).read_text(encoding="utf-8")
    assert not re.search(r"""["']!!["']""", code), f'{name}에 "!!"가 직접 적혀 있다'
    assert not re.search(r"CONF_DAYS\s*,\s*30\b", code), f"{name}에 기간 30이 직접 적혀 있다"


# ---- #24 서비스 이름·설명 번역 ----

def test_services_yaml_has_no_hardcoded_text():
    """Given services.yaml
    Then refresh 서비스의 이름·설명을 직접 적지 않는다(번역 파일이 언어별로 채운다)."""
    services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
    assert "refresh" in services
    assert not {"name", "description"} & set(services["refresh"] or {})


@pytest.mark.parametrize("lang, korean", [("en", False), ("ko", True)])
async def test_refresh_service_name_follows_language(hass: HomeAssistant, lang, korean) -> None:
    """Scenario Outline: refresh 서비스의 이름과 설명이 화면 언어로 나온다."""
    # When HA가 서비스 번역을 불러오면
    translations = await async_get_translations(hass, lang, "services", [DOMAIN])

    # Then 이름과 설명이 있고, 영어 화면에는 한국어가 섞이지 않는다
    name = translations.get(f"component.{DOMAIN}.services.refresh.name")
    description = translations.get(f"component.{DOMAIN}.services.refresh.description")
    assert name and description
    assert bool(re.search(r"[가-힣]", name + description)) is korean


# ---- #25 쓰지 않는 오류 문구 ----

@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("section", ["config", "options"])
def test_translation_errors_are_all_used_by_the_flow(lang, section):
    """Given 번역 파일의 오류 문구
    Then 설정 흐름이 돌려주는 오류(ERROR_*)만 있다(쓰지 않는 문구가 남지 않는다)."""
    used = {value for name, value in vars(config_flow).items() if name.startswith("ERROR_")}
    data = json.loads((COMPONENT / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
    unused = set(data[section].get("error", {})) - used
    assert not unused, f"{lang}.json {section}.error에 쓰지 않는 키: {sorted(unused)}"
