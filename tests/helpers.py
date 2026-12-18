"""custom_calendar 테스트에서 되풀이되는 Given/When 단계."""
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.custom_calendar.const import DOMAIN

ENTITY_ID = "calendar.family"


async def given_custom_calendar(
    hass: HomeAssistant, cal_ids, unique_id: str = "family", **options
) -> MockConfigEntry:
    """Given 원본(cal_ids)을 묶은 Custom Calendar 하나가 설정되어 있다.

    엔티티 ID는 calendar.<unique_id>가 된다.
    """
    data = {"cal_id": cal_ids, "name": unique_id, "unique_id": unique_id, **options}
    entry = MockConfigEntry(domain=DOMAIN, title=unique_id, data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def entity_of(hass: HomeAssistant, entity_id: str = ENTITY_ID):
    """설정된 FilteredCalendar 엔티티 객체를 꺼낸다.

    calendar 통합이 엔티티를 담아 두는 DATA_COMPONENT를 쓴다. HA 내부 구조라
    requirements_test.txt의 HA 버전을 올릴 때 이 부분이 그대로인지 확인한다.
    """
    return hass.data[DATA_COMPONENT].get_entity(entity_id)


def serialize_like_frontend(schema):
    """설정 폼의 data_schema를 HA가 화면(프런트엔드)으로 보낼 때와 같은 방식으로 변환한다.

    스키마에 변환할 수 없는 검증기가 있으면 실제 HA에서는 설정 화면이 500 오류로 열리지 않는다.
    HA 버전에 따라 변환 라이브러리가 다르다(예전: voluptuous_serialize, 2026.12~: probatio).
    둘 중 설치된 쪽을 HA와 같은 인자로 부른다.
    """
    try:
        import probatio
    except ImportError:
        import voluptuous_serialize

        return voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)
    return probatio.to_field_list(schema, custom_serializer=cv.custom_serializer)
