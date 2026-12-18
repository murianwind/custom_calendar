import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from .const import (
    DOMAIN, CONF_CAL_ID, CONF_SEARCH, CONF_OFFSET, 
    CONF_DAYS, CONF_UNIQUE_ID, DEFAULT_DAYS, MAX_DAYS, as_cal_id_list
)

ERROR_OFFSET_BLANK = "offset_blank"


def _offset_errors(user_input) -> dict[str, str]:
    """오프셋 구분자가 비었거나 공백뿐이면 폼 오류를 돌려준다.

    비어 있으면 거의 모든 제목에 들어 있는 것으로 보여 오프셋 검사가 엉뚱하게 동작한다.
    검증 함수를 스키마에 넣으면 HA가 설정 화면을 만들 때 스키마를 변환하지 못해
    500 오류가 나므로, 스키마는 str로 두고 여기서 확인해 오류 문구를 보여 준다.
    """
    if not user_input.get(CONF_OFFSET, "").strip():
        return {CONF_OFFSET: ERROR_OFFSET_BLANK}
    return {}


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
                return self.async_create_entry(title=user_input["name"], data=user_input)

        data_schema = vol.Schema({
            vol.Required(CONF_CAL_ID): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["calendar", "todo"], multiple=True)
            ),
            vol.Required("name"): str,
            vol.Required(CONF_UNIQUE_ID): str,
            vol.Optional(CONF_SEARCH, default=""): str,
            vol.Optional(CONF_OFFSET, default="!!"): str,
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
        if user_input is not None:
            errors = _offset_errors(user_input)
            if not errors:
                # 수정된 내용을 저장
                return self.async_create_entry(title="", data=user_input)

        # 기존 설정값(data)과 수정값(options) 병합 (self._entry 사용)
        options = {**self._entry.data, **self._entry.options}
        # 1.0.x에서 넘어온 문자열 cal_id도 다중 선택 UI에 맞게 리스트로 변환
        current_cal_ids = as_cal_id_list(options.get(CONF_CAL_ID))

        data_schema = vol.Schema({
            vol.Required(CONF_CAL_ID, default=current_cal_ids): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["calendar", "todo"], multiple=True)
            ),
            vol.Optional(CONF_SEARCH, default=options.get(CONF_SEARCH, "")): str,
            vol.Optional(CONF_OFFSET, default=options.get(CONF_OFFSET, "!!")): str,
            vol.Optional(CONF_DAYS, default=options.get(CONF_DAYS, DEFAULT_DAYS)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=MAX_DAYS)
            ),
        })
        if user_input is not None:
            # 오류로 다시 보여 줄 때 입력한 값을 그대로 채워 둔다.
            data_schema = self.add_suggested_values_to_schema(data_schema, user_input)

        # [수정 1] 구성 화면에서도 {max_days} 변수 전달
        return self.async_show_form(
            step_id="init", 
            data_schema=data_schema,
            errors=errors,
            description_placeholders={"max_days": MAX_DAYS}
        )
