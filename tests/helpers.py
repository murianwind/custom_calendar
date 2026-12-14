"""custom_calendar 테스트에서 되풀이되는 Given/When 단계."""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.custom_calendar.const import DOMAIN

ENTITY_ID = "calendar.family"


async def given_custom_calendar(hass: HomeAssistant, cal_ids, **options) -> MockConfigEntry:
    """Given 원본(cal_ids)을 묶은 Custom Calendar 하나가 설정되어 있다."""
    data = {"cal_id": cal_ids, "name": "가족", "unique_id": "family", **options}
    entry = MockConfigEntry(domain=DOMAIN, title="가족", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def entity_of(hass: HomeAssistant):
    """설정된 FilteredCalendar 엔티티 객체를 꺼낸다."""
    component = hass.data["entity_components"]["calendar"]
    return component.get_entity(ENTITY_ID)
