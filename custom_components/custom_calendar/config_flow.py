import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector
from homeassistant.util import slugify
from .const import (
    DOMAIN, CONF_CAL_ID, CONF_SEARCH, CONF_OFFSET, 
    CONF_DAYS, CONF_UNIQUE_ID, DEFAULT_DAYS, DEFAULT_OFFSET, MAX_DAYS, as_cal_id_list
)

ERROR_OFFSET_BLANK = "offset_blank"
ERROR_SOURCE_LOOP = "source_loop"
ERROR_UNIQUE_ID_TAKEN = "unique_id_taken"


def _offset_errors(user_input) -> dict[str, str]:
    """오프셋 구분자가 비었거나 공백뿐이면 폼 오류를 돌려준다.

    비어 있으면 거의 모든 제목에 들어 있는 것으로 보여 오프셋 검사가 엉뚱하게 동작한다.
    검증 함수를 스키마에 넣으면 HA가 설정 화면을 만들 때 스키마를 변환하지 못해
    500 오류가 나므로, 스키마는 str로 두고 여기서 확인해 오류 문구를 보여 준다.
    """
    if not user_input.get(CONF_OFFSET, "").strip():
        return {CONF_OFFSET: ERROR_OFFSET_BLANK}
    return {}


def _entity_id_for_unique_id(unique_id) -> str:
    """고유 ID로 만들어질 엔티티 ID (calendar.py와 같은 규칙)."""
    return f"calendar.{slugify(unique_id)}"


def _entity_id_of_entry(hass, entry) -> str:
    """설정 항목이 만든 달력 엔티티 ID. 등록 전이면 고유 ID로 만들어질 ID."""
    for reg_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if reg_entry.domain == "calendar":
            return reg_entry.entity_id
    config = {**entry.data, **entry.options}
    return _entity_id_for_unique_id(config.get(CONF_UNIQUE_ID, entry.entry_id))


def _source_loop_errors(hass, own_entity_id, selected, own_entry_id=None) -> dict[str, str]:
    """고른 원본을 따라가다 자기 자신으로 돌아오면(직접이든 다른 Custom Calendar를 거쳐서든) 폼 오류.

    자기 자신이 원본이면 조회가 끝없이 반복된다. 다른 Custom Calendar의 원본은 저장된 설정으로
    따라가고, 지금 고치는 항목(own_entry_id)은 새로 고른 원본(selected)으로 본다.
    """
    graph = {
        _entity_id_of_entry(hass, entry): as_cal_id_list({**entry.data, **entry.options}.get(CONF_CAL_ID))
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.entry_id != own_entry_id
    }
    pending, visited = list(as_cal_id_list(selected)), set()
    while pending:
        entity_id = pending.pop()
        if entity_id == own_entity_id:
            return {CONF_CAL_ID: ERROR_SOURCE_LOOP}
        if entity_id not in visited:
            visited.add(entity_id)
            pending.extend(graph.get(entity_id, []))
    return {}


def _unique_id_errors(hass, unique_id) -> dict[str, str]:
    """고유 ID로 만들어질 엔티티 ID가 이미 쓰이면 폼 오류.

    표기만 다른 고유 ID(company_trip과 Company Trip)는 같은 엔티티 ID가 되어, 새 엔티티에
    접미사가 붙는다. 기존 항목의 고유 ID 저장값은 바꾸지 않고 새 입력만 막는다.
    """
    entity_id = _entity_id_for_unique_id(unique_id)
    taken = (
        er.async_get(hass).async_get(entity_id) is not None
        or hass.states.get(entity_id) is not None
        or any(
            _entity_id_of_entry(hass, entry) == entity_id
            for entry in hass.config_entries.async_entries(DOMAIN)
        )
    )
    return {CONF_UNIQUE_ID: ERROR_UNIQUE_ID_TAKEN} if taken else {}


class CustomCalendarConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """최초 설치 시 설정 흐름."""
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            errors = _offset_errors(user_input)
            if not errors:
                # 동일한 고유 ID로 이미 등록된 항목이 있으면 중복 생성을 막는다.
                await self.async_set_unique_id(user_input[CONF_UNIQUE_ID])
                self._abort_if_unique_id_configured()
                errors = _unique_id_errors(self.hass, user_input[CONF_UNIQUE_ID]) or _source_loop_errors(
                    self.hass, _entity_id_for_unique_id(user_input[CONF_UNIQUE_ID]), user_input[CONF_CAL_ID]
                )
            if not errors:
                return self.async_create_entry(title=user_input["name"], data=user_input)

        data_schema = vol.Schema({
            vol.Required(CONF_CAL_ID): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["calendar", "todo"], multiple=True)
            ),
            vol.Required("name"): str,
            vol.Required(CONF_UNIQUE_ID): str,
            vol.Optional(CONF_SEARCH, default=""): str,
            vol.Optional(CONF_OFFSET, default=DEFAULT_OFFSET): str,
            vol.Optional(CONF_DAYS, default=DEFAULT_DAYS): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=MAX_DAYS)
            ),
        })
        if user_input is not None:
            # 오류로 다시 보여 줄 때 입력한 값을 그대로 채워 둔다.
            data_schema = self.add_suggested_values_to_schema(data_schema, user_input)

        # [수정 1] 번역 파일의 {max_days} 변수를 위해 description_placeholders 추가
        return self.async_show_form(
            step_id="user", 
            data_schema=data_schema, 
            errors=errors,
            description_placeholders={"max_days": MAX_DAYS}
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """설정 수정(Options) 화면으로 연결."""
        return CustomCalendarOptionsFlowHandler(config_entry)


class CustomCalendarOptionsFlowHandler(config_entries.OptionsFlow):
    """설치 후 '구성(Configure)' 버튼을 눌렀을 때의 흐름."""

    def __init__(self, config_entry):
        # [수정 2] HA 최신 버전 충돌 방지: self.config_entry 대신 self._entry 사용
        self._entry = config_entry

    async def async_step_init(self, user_input=None):
        errors = {}
        own_entity_id = _entity_id_of_entry(self.hass, self._entry)
        if user_input is not None:
            # HA 화면은 비운 선택 입력란의 키를 빼고 보낸다. 검색어를 지웠으면 빈 검색어(모든 항목)로
            # 저장해야 data의 옛 검색어가 병합에서 되살아나지 않는다. 오프셋을 지웠으면 빈 값으로 보고
            # 오류를 보여 준다.
            user_input = {CONF_SEARCH: "", CONF_OFFSET: "", **user_input}
            errors = _offset_errors(user_input) or _source_loop_errors(
                self.hass, own_entity_id, user_input[CONF_CAL_ID], self._entry.entry_id
            )
            if not errors:
                # 수정된 내용을 저장
                return self.async_create_entry(title="", data=user_input)

        # 기존 설정값(data)과 수정값(options) 병합 (self._entry 사용)
        options = {**self._entry.data, **self._entry.options}
        # 1.0.x에서 넘어온 문자열 cal_id도 다중 선택 UI에 맞게 리스트로 변환.
        # 예전에 자기 자신을 원본으로 저장했으면 선택기가 제외하는 값이라 그대로 채우면 제출이
        # 거절되므로 빼고 채운다. 남는 원본이 없으면 기본값 없이 두어 화면에서 새로 고르게 한다.
        current_cal_ids = [
            cal_id for cal_id in as_cal_id_list(options.get(CONF_CAL_ID)) if cal_id != own_entity_id
        ]
        cal_id_key = (
            vol.Required(CONF_CAL_ID, default=current_cal_ids) if current_cal_ids else vol.Required(CONF_CAL_ID)
        )

        # 검색어와 오프셋은 기본값(default)이 아니라 미리 채운 값(suggested_value)으로 둔다.
        # 기본값으로 두면 입력란을 비워 제출할 때 이전 값이 다시 채워진다.
        data_schema = vol.Schema({
            cal_id_key: selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=["calendar", "todo"], multiple=True, exclude_entities=[own_entity_id]
                )
            ),
            vol.Optional(CONF_SEARCH): str,
            vol.Optional(CONF_OFFSET): str,
            vol.Optional(CONF_DAYS, default=options.get(CONF_DAYS, DEFAULT_DAYS)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=MAX_DAYS)
            ),
        })
        # 오류로 다시 보여 줄 때는 입력한 값을, 처음 열 때는 저장된 값을 채워 둔다.
        suggested = user_input if user_input is not None else {
            CONF_SEARCH: options.get(CONF_SEARCH, ""),
            CONF_OFFSET: options.get(CONF_OFFSET, DEFAULT_OFFSET),
        }
        data_schema = self.add_suggested_values_to_schema(data_schema, suggested)

        # [수정 1] 구성 화면에서도 {max_days} 변수 전달
        return self.async_show_form(
            step_id="init", 
            data_schema=data_schema,
            errors=errors,
            description_placeholders={"max_days": MAX_DAYS}
        )
