import logging
from datetime import datetime, timedelta
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util, slugify
from .const import (
    CONF_CAL_ID, CONF_SEARCH, CONF_OFFSET,
    CONF_DAYS, CONF_UNIQUE_ID, MAX_DAYS, SIGNAL_REFRESH, TODO_EVENT_DURATION_MINUTES,
    as_cal_id_list,
)

_LOGGER = logging.getLogger(__name__)
SYNC_NOT_COMPLETED = "Sync from server has not completed"


class AllSourcesFailed(Exception):
    """조회할 수 있는 원본이 하나도 응답하지 못했다."""


async def async_setup_entry(hass, config_entry, async_add_entities):
    config = {**config_entry.data, **config_entry.options}
    async_add_entities([FilteredCalendar(hass, config, config_entry.entry_id)], True)

class FilteredCalendar(CalendarEntity):
    def __init__(self, hass, data, entry_id):
        self.hass = hass
        # 1.0.x는 cal_id가 문자열 하나였고, 이후 버전은 여러 개를 리스트로 저장한다.
        # as_cal_id_list가 두 형태를 모두 리스트로 정규화해준다.
        self._parent_ids = as_cal_id_list(data[CONF_CAL_ID])
        self._attr_name = data["name"]
        self._search = data.get(CONF_SEARCH, "").lower()
        self._offset_char = data.get(CONF_OFFSET, "!!")
        self._days = min(data.get(CONF_DAYS, 30), MAX_DAYS)
        self._attr_unique_id = data.get(CONF_UNIQUE_ID, entry_id)
        self.entity_id = f"calendar.{slugify(self._attr_unique_id)}"
        
        self._event: CalendarEvent | None = None
        self._offset_reached = False

    async def async_added_to_hass(self):
        """엔티티가 HA에 추가될 때 실행."""
        # 1. 자동 감지: 원본 달력의 상태가 변할 때 감시 (부활 감지)
        @callback
        def _async_state_changed(event):
            new_state = event.data.get("new_state")
            if new_state and new_state.state not in [STATE_UNAVAILABLE, STATE_UNKNOWN]:
                _LOGGER.debug("%s: 원본 달력 활성화 감지, 업데이트 시작", self.entity_id)
                self.async_schedule_update_ha_state(True)

        self.async_on_remove(
            async_track_state_change_event(self.hass, self._parent_ids, _async_state_changed)
        )

        # 2. 수동 서비스 대응: custom_calendar.refresh 서비스 호출 시 작동
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_REFRESH, self._force_refresh)
        )

    async def _force_refresh(self):
        """서비스 신호를 받았을 때 강제 업데이트 수행."""
        _LOGGER.debug("%s: 강제 갱신 신호를 수신했습니다.", self.entity_id)
        await self.async_update_ha_state(True)

    @property
    def name(self): return self._attr_name

    @property
    def unique_id(self): return self._attr_unique_id

    @property
    def event(self) -> CalendarEvent | None: return self._event

    @property
    def available(self) -> bool:
        """지정된 원본 달력이 하나도 남아있지 않을 때만 unavailable로 표시.

        원본 달력이 일시적으로 unavailable/unknown 상태인 것은 정상 범위로 보고
        available을 유지한다 (재동기화되면 자동 감지 로직이 갱신을 트리거함).
        엔티티 자체가 삭제되어 존재하지 않는 경우에만 unavailable로 전환한다.
        """
        return bool(self._available_parent_ids())

    @property
    def extra_state_attributes(self):
        if not self._event:
            return {"offset_reached": False, "friendly_name": self._attr_name}
        start = self._event.start
        end = self._event.end
        start_str = start.strftime("%Y-%m-%d %H:%M:%S") if isinstance(start, datetime) else f"{start.isoformat()} 00:00:00"
        end_str = end.strftime("%Y-%m-%d %H:%M:%S") if isinstance(end, datetime) else f"{end.isoformat()} 00:00:00"
        return {
            "message": self._event.summary,
            "all_day": self._event.all_day,
            "start_time": start_str,
            "end_time": end_str,
            "location": self._event.location or "",
            "description": self._event.description or "",
            "offset_reached": self._offset_reached,
            "friendly_name": self._event.summary
        }

    def _parse_event_time(self, raw_time_str):
        if not raw_time_str: return None
        if len(raw_time_str) == 10: return dt_util.parse_date(raw_time_str)
        parsed_dt = dt_util.parse_datetime(raw_time_str)
        if parsed_dt and parsed_dt.tzinfo is None:
            parsed_dt = dt_util.as_local(parsed_dt)
        return parsed_dt

    def _available_parent_ids(self):
        """현재 HA에 존재하는(등록된) 원본 엔티티만 반환 (달력/할일목록 공통)."""
        return [pid for pid in self._parent_ids if self.hass.states.get(pid) is not None]

    def _is_ready(self, entity_id):
        """원본이 조회할 수 있는 상태인지 (unavailable/unknown이면 아직 준비되지 않음)."""
        return self.hass.states.get(entity_id).state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    @staticmethod
    def _domain(entity_id):
        return entity_id.split(".", 1)[0]

    def _matches_search(self, summary):
        return not self._search or self._search in summary.lower()

    async def _fetch_calendar_events(self, calendar_id, start_date_time, end_date_time):
        """calendar.* 원본 하나에서 검색어에 맞는 일정을 CalendarEvent 리스트로 가져온다."""
        response = await self.hass.services.async_call(
            "calendar", "get_events",
            {"start_date_time": start_date_time, "end_date_time": end_date_time},
            target={"entity_id": [calendar_id]},
            blocking=True, return_response=True,
        )

        events = []
        for e in response.get(calendar_id, {}).get("events", []):
            summary = e.get("summary", "")
            if self._matches_search(summary):
                e_start = self._parse_event_time(e.get("start"))
                e_end = self._parse_event_time(e.get("end"))
                if e_start and e_end:
                    events.append(CalendarEvent(
                        summary=summary, start=e_start, end=e_end,
                        location=e.get("location"), description=e.get("description"),
                    ))
        return events

    async def _fetch_todo_events(self, todo_id):
        """todo.* 원본 하나에서 검색어에 맞고 마감일이 있는 항목만 CalendarEvent 리스트로 변환한다.

        - 마감일이 없는 항목은 캘린더에 표시할 시작 시각이 없으므로 제외한다
          (목록 전체가 아니라 항목 단위로 마감일 유무를 판단한다).
        - 완료(completed) 항목도 함께 가져오되, 제목 앞에 완료 표시를 붙인다.
        """
        response = await self.hass.services.async_call(
            "todo", "get_items",
            {"status": ["needs_action", "completed"]},
            target={"entity_id": [todo_id]},
            blocking=True, return_response=True,
        )

        events = []
        for item in response.get(todo_id, {}).get("items", []):
            due = item.get("due")
            if not due:
                continue  # 마감일 없는 항목은 캘린더 이벤트로 만들 수 없어 건너뜀
            summary = item.get("summary", "")
            if not self._matches_search(summary):
                continue
            item_start = self._parse_event_time(due)
            if not item_start:
                continue
            if isinstance(item_start, datetime):
                item_end = item_start + timedelta(minutes=TODO_EVENT_DURATION_MINUTES)
            else:
                item_end = item_start + timedelta(days=1)  # 종일 이벤트 (마감 시각 없음)
            display_summary = f"✅ {summary}" if item.get("status") == "completed" else summary
            events.append(CalendarEvent(
                summary=display_summary, start=item_start, end=item_end,
                location=None, description=item.get("description"),
            ))
        return events

    async def _fetch_source_events(self, parent_id, start_date_time, end_date_time):
        """원본 하나(달력 또는 할일목록)에서 검색어에 맞는 항목을 가져온다."""
        if self._domain(parent_id) == "todo":
            return await self._fetch_todo_events(parent_id)
        return await self._fetch_calendar_events(parent_id, start_date_time, end_date_time)

    def _log_source_failure(self, parent_id, err):
        if SYNC_NOT_COMPLETED in str(err):
            _LOGGER.debug(
                "%s: 원본(%s)이 아직 서버와 동기화 중이라 이번에는 건너뜁니다.",
                self.entity_id, parent_id,
            )
        else:
            _LOGGER.warning("%s: 원본(%s) 조회 실패, 이번에는 건너뜁니다: %s", self.entity_id, parent_id, err)

    async def _fetch_matching_events(self, start_date_time, end_date_time):
        """지정된 원본(달력+할일목록)에서 검색어에 맞는 항목을 하나의 목록으로 합친다.

        원본마다 따로 조회해서, 실패하거나 unavailable/unknown인 원본만 건너뛰고
        나머지 원본의 항목으로 목록을 만든다.
        조회할 수 있는 원본이 하나도 응답하지 못하면 AllSourcesFailed를 던진다.
        """
        available_ids = self._available_parent_ids()
        if not available_ids:
            return []

        events = []
        any_succeeded = False
        for parent_id in available_ids:
            if not self._is_ready(parent_id):
                continue
            try:
                events.extend(
                    await self._fetch_source_events(parent_id, start_date_time, end_date_time)
                )
            except Exception as err:  # 원본 하나의 실패가 나머지를 막지 않게 한다
                self._log_source_failure(parent_id, err)
            else:
                any_succeeded = True

        if not any_succeeded:
            raise AllSourcesFailed(available_ids)
        return events

    async def async_get_events(self, hass, start_date, end_date):
        try:
            return await self._fetch_matching_events(start_date.isoformat(), end_date.isoformat())
        except Exception as e:
            _LOGGER.debug("%s: async_get_events 조회 실패, 빈 목록 반환: %s", self.entity_id, e)
            return []

    async def async_update(self):
        start = dt_util.now()
        end = start + timedelta(days=self._days)
        try:
            matching_events = await self._fetch_matching_events(start.isoformat(), end.isoformat())
            if not matching_events:
                self._event, self._offset_reached = None, False
            else:
                def get_sort_key(ev):
                    if isinstance(ev.start, datetime): return ev.start
                    return dt_util.as_local(datetime.combine(ev.start, datetime.min.time()))
                matching_events.sort(key=get_sort_key)
                self._event = matching_events[0]
                self._offset_reached = self._check_offset(self._event.summary, self._event.start)
        except AllSourcesFailed:
            # 동기화 중 값이 비었다 채워지는 깜빡임을 막기 위해 이전 일정을 그대로 둔다.
            _LOGGER.debug(
                "%s: 조회할 수 있는 원본이 없어 이전 일정을 유지합니다. 다음 주기에 다시 시도합니다.",
                self.entity_id,
            )
        except Exception as e:
            _LOGGER.error("Update failed: %s", e)

    def _check_offset(self, summary, start_time):
        if self._offset_char not in summary: return False
        try:
            digits = "".join(filter(str.isdigit, summary.split(self._offset_char)[-1]))
            if not digits: return False
            start_dt = start_time if isinstance(start_time, datetime) else dt_util.as_local(datetime.combine(start_time, datetime.min.time()))
            return dt_util.now() >= (start_dt - timedelta(minutes=int(digits)))
        except Exception: return False
