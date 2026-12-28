import asyncio
import logging
from datetime import datetime, timedelta
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from .const import (
    CONF_CAL_ID, CONF_SEARCH, CONF_OFFSET,
    CONF_DAYS, CONF_UNIQUE_ID, DEFAULT_DAYS, DEFAULT_OFFSET, MAX_DAYS, SIGNAL_REFRESH, TODO_EVENT_DURATION_MINUTES,
    as_cal_id_list,
)
from .sources import entity_id_for_unique_id, entity_id_of_entry, loop_sources

_LOGGER = logging.getLogger(__name__)
SYNC_NOT_COMPLETED = "Sync from server has not completed"


def _as_local_datetime(value):
    """일정의 시작/끝(날짜 또는 시각)을 비교할 수 있는 로컬 시각으로 바꾼다."""
    if isinstance(value, datetime):
        return value
    return dt_util.as_local(datetime.combine(value, datetime.min.time()))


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
        self._offset_char = data.get(CONF_OFFSET, DEFAULT_OFFSET)
        self._days = min(data.get(CONF_DAYS, DEFAULT_DAYS), MAX_DAYS)
        self._attr_unique_id = data.get(CONF_UNIQUE_ID, entry_id)
        self.entity_id = entity_id_for_unique_id(self._attr_unique_id)
        self._entry_id = entry_id
        
        self._event: CalendarEvent | None = None
        self._offset_reached = False
        # 원본별로 마지막에 받은 항목. 원본이 잠시 실패할 때 현재 일정을 정하는 데 대신 쓴다.
        self._last_source_events: dict[str, list[CalendarEvent]] = {}
        # 실패 경고를 이미 남긴 원본. 복구되기 전까지 같은 경고를 반복하지 않는다.
        self._warned_sources: set[str] = set()
        # 순환이라 빼고 읽는다고 이미 경고한 원본. 순환이 풀리기 전까지 반복하지 않는다.
        self._warned_loops: set[str] = set()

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
        return bool(self._existing_parent_states())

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

    def _existing_parent_states(self):
        """현재 HA에 존재하는(등록된) 원본의 (엔티티 ID, 상태) 목록 (달력/할일목록 공통)."""
        states = ((pid, self.hass.states.get(pid)) for pid in self._parent_ids)
        return [(pid, state) for pid, state in states if state is not None]

    @staticmethod
    def _domain(entity_id):
        return entity_id.split(".", 1)[0]

    def _matches_search(self, summary):
        return not self._search or self._search in summary.lower()

    def _looping_sources(self) -> set[str]:
        """조회하면 자기 자신으로 되돌아오는 원본. 새로 발견한 것은 경고를 남긴다.

        설정 화면이 막기 전에 저장한 항목에 남아 있을 수 있다. 다른 항목의 설정이 바뀌면
        결과가 달라지므로 조회할 때마다 다시 판단한다.
        """
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        own_entity_id = entity_id_of_entry(self.hass, entry)
        loops = loop_sources(self.hass, own_entity_id, self._parent_ids, self._entry_id)
        for parent_id in sorted(loops - self._warned_loops):
            _LOGGER.warning(
                "%s: 원본(%s)은 자기 자신으로 돌아오는 순환이라 빼고 읽습니다(그 원본을 거쳐 오던 다른 일정도 빠집니다). 구성 화면에서 원본을 고쳐 주세요.",
                self.entity_id, parent_id,
            )
        self._warned_loops = loops
        return loops

    async def _fetch_calendar_events(self, calendar_id, start, end):
        """calendar.* 원본 하나에서 start~end와 겹치고 검색어에 맞는 일정을 CalendarEvent 리스트로 가져온다."""
        response = await self.hass.services.async_call(
            "calendar", "get_events",
            {"start_date_time": start.isoformat(), "end_date_time": end.isoformat()},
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

    async def _fetch_todo_events(self, todo_id, start, end, include_completed):
        """todo.* 원본 하나에서 검색어에 맞고 마감일이 있는 항목을 CalendarEvent 리스트로 변환한다.

        - 마감일이 없는 항목은 캘린더에 표시할 시작 시각이 없으므로 제외한다
          (목록 전체가 아니라 항목 단위로 마감일 유무를 판단한다).
        - todo.get_items는 기간을 받지 않으므로, start~end와 겹치는 항목만 직접 고른다.
          그래서 마감이 지난 할일은 현재 시각부터의 기간에 들지 않아 빠진다.
        - include_completed면 완료(completed) 항목도 제목 앞에 완료 표시를 붙여 함께 가져온다.
        - start/end는 timezone-aware datetime이어야 한다(HA가 넘기는 값, dt_util.now() 기준 값).
        """
        statuses = ["needs_action", "completed"] if include_completed else ["needs_action"]
        response = await self.hass.services.async_call(
            "todo", "get_items",
            {"status": statuses},
            target={"entity_id": [todo_id]},
            blocking=True, return_response=True,
        )

        events = []
        for item in response.get(todo_id, {}).get("items", []):
            event = self._todo_item_to_event(item)
            if event and _as_local_datetime(event.start) < end and _as_local_datetime(event.end) > start:
                events.append(event)
        return events

    def _todo_item_to_event(self, item):
        """할일 항목 하나를 CalendarEvent로 바꾼다. 마감일이 없거나 검색어에 맞지 않으면 None."""
        due = item.get("due")
        if not due:
            return None  # 마감일 없는 항목은 캘린더 이벤트로 만들 수 없음
        summary = item.get("summary", "")
        if not self._matches_search(summary):
            return None
        item_start = self._parse_event_time(due)
        if not item_start:
            return None
        if isinstance(item_start, datetime):
            item_end = item_start + timedelta(minutes=TODO_EVENT_DURATION_MINUTES)
        else:
            item_end = item_start + timedelta(days=1)  # 종일 이벤트 (마감 시각 없음)
        display_summary = f"✅ {summary}" if item.get("status") == "completed" else summary
        return CalendarEvent(
            summary=display_summary, start=item_start, end=item_end,
            location=None, description=item.get("description"),
        )

    async def _fetch_source_events(self, parent_id, start, end, include_completed_todos):
        """원본 하나(달력 또는 할일목록)에서 start~end와 겹치고 검색어에 맞는 항목을 가져온다."""
        if self._domain(parent_id) == "todo":
            return await self._fetch_todo_events(parent_id, start, end, include_completed_todos)
        return await self._fetch_calendar_events(parent_id, start, end)

    def _report_source_failure(self, parent_id, err, where):
        """원본 실패를 기록한다. 정기 갱신(where="정기 갱신")과 달력 화면 조회가 같은 경고 상태를 쓴다.

        동기화 미완료는 debug. 그 밖의 실패는 정기 갱신이 다시 성공할 때까지 두 경로를 합쳐 한 번만 경고한다.
        """
        if SYNC_NOT_COMPLETED in str(err):
            _LOGGER.debug("%s: %s 중 원본(%s)이 아직 서버와 동기화 중이라 이번에는 건너뜁니다.",
                          self.entity_id, where, parent_id)
        elif parent_id in self._warned_sources:
            _LOGGER.debug("%s: %s 중 원본(%s) 조회가 계속 실패합니다: %s", self.entity_id, where, parent_id, err)
        else:
            self._warned_sources.add(parent_id)
            _LOGGER.warning("%s: %s 중 원본(%s) 조회 실패, 이번에는 건너뜁니다: %s",
                            self.entity_id, where, parent_id, err)

    def _report_source_recovered(self, parent_id):
        if parent_id in self._warned_sources:
            self._warned_sources.discard(parent_id)
            _LOGGER.info("%s: 원본(%s) 조회가 다시 성공합니다.", self.entity_id, parent_id)

    def _report_source_health(self, fetched, errors):
        """정기 갱신 결과로 원본별 실패·복구를 기록한다 (unavailable/unknown은 기록하지 않음)."""
        for parent_id, err in errors.items():
            if err is not None:
                self._report_source_failure(parent_id, err, "정기 갱신")
        for parent_id in fetched:
            self._report_source_recovered(parent_id)

    async def _collect_source_events(self, start, end, include_completed_todos):
        """원본들을 동시에 조회해 (원본별 항목, 원본별 조회 오류)를 돌려준다.

        start/end는 timezone-aware datetime이다.

        - HA에 없는 원본은 실패로 보지 않고 건너뛴다.
        - 자기 자신으로 되돌아오는 순환 원본은 조회하지 않는다.
        - unavailable/unknown 원본은 조회하지 않고, 오류 값 None으로 실패에 넣는다.
        - 조회 예외는 그 원본 하나의 실패로만 처리해 나머지 원본을 막지 않는다.
        기록(로그)은 하지 않는다. 정기 갱신과 달력 화면이 각자 다르게 기록한다.
        """
        to_query, errors = [], {}
        loops = self._looping_sources()
        for parent_id, state in self._existing_parent_states():
            if parent_id in loops:
                continue
            if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                errors[parent_id] = None
            else:
                to_query.append(parent_id)

        results = await asyncio.gather(
            *(self._fetch_source_events(pid, start, end, include_completed_todos) for pid in to_query),
            return_exceptions=True,  # 원본 하나의 실패가 나머지를 막지 않게 한다
        )

        fetched = {}
        for parent_id, result in zip(to_query, results):
            if isinstance(result, BaseException):
                errors[parent_id] = result
            else:
                fetched[parent_id] = result
        return fetched, errors

    def _previous_events_of(self, parent_ids, now):
        """실패한 원본들이 마지막으로 준 항목 중 아직 끝나지 않은 것."""
        return [
            ev
            for parent_id in parent_ids
            for ev in self._last_source_events.get(parent_id, [])
            if _as_local_datetime(ev.end) > now
        ]

    async def async_get_events(self, hass, start_date, end_date):
        """달력 화면용 조회. 정상 원본의 항목만 보여 준다.

        완료한 할일도 ✅와 함께 보여 준다.
        요청 기간이 매번 달라 직전 값을 쓰지 않는다. 원본 실패는 정기 갱신과 같은 경고 상태로 기록하고,
        복구 판단(경고 상태 해제)은 정기 갱신만 한다.
        """
        fetched, errors = await self._collect_source_events(start_date, end_date, include_completed_todos=True)
        for parent_id, err in errors.items():
            if err is not None:
                self._report_source_failure(parent_id, err, "달력 화면 조회")
        return [ev for events in fetched.values() for ev in events]

    async def async_update(self):
        """현재 일정(가장 이른 항목)을 정한다. 완료한 할일은 후보에서 뺀다.

        - 실패한 원본은 마지막으로 받은 항목 중 끝나지 않은 것을 대신 쓴다(동기화 중 깜빡임 방지).
          직전 항목은 메모리에만 있어 HA 재시작 뒤에는 원본이 한 번 성공해야 생긴다.
        - 새로 받은 항목도 직전 항목도 없이 실패만 있으면 이전 일정을 그대로 둔다.
        - 한 원본이라도 성공하면 그 결과로 정한다. 모두 끝났거나 비어 있으면 현재 일정을 비운다.
        - 원본 조회 예외는 원본별로 처리한다. 그 밖의 예상하지 못한 예외는 HA의 기본 업데이트
          오류 처리(로그 기록, 이전 상태 유지)에 맡긴다.
        """
        start = dt_util.now()
        end = start + timedelta(days=self._days)
        fetched, errors = await self._collect_source_events(start, end, include_completed_todos=False)
        self._report_source_health(fetched, errors)

        failed = list(errors)
        if failed and not fetched and not any(pid in self._last_source_events for pid in failed):
            _LOGGER.debug(
                "%s: 조회할 수 있는 원본이 없어 이전 일정을 유지합니다. 다음 주기에 다시 시도합니다.",
                self.entity_id,
            )
            return

        self._last_source_events.update(fetched)
        events = [ev for evs in fetched.values() for ev in evs] + self._previous_events_of(failed, start)
        if not events:
            self._event, self._offset_reached = None, False
            return
        self._event = min(events, key=lambda ev: _as_local_datetime(ev.start))
        self._offset_reached = self._check_offset(self._event.summary, self._event.start)

    def _check_offset(self, summary, start_time):
        """제목의 오프셋(예: "회의 !!30")으로 지금이 시작 N분 전 이후인지 판단한다.

        오프셋 문자가 비었거나 공백뿐이면(예전 설정에서 저장된 값) 검사하지 않는다.
        분은 0~9 숫자만 읽는다(위첨자·원문자처럼 int()가 못 읽는 숫자 모양 문자는 버린다).
        """
        if not self._offset_char.strip() or self._offset_char not in summary:
            return False
        digits = "".join(filter(str.isdecimal, summary.split(self._offset_char)[-1]))
        if not digits:
            return False
        try:
            offset = timedelta(minutes=int(digits))
            return dt_util.now() >= _as_local_datetime(start_time) - offset
        except (ValueError, OverflowError):  # int()가 못 읽는 긴 자릿수, 표현할 수 없을 만큼 큰 분
            return False
