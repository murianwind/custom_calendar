"""원본 달력(calendar.*)과 할일목록(todo.*)을 흉내 내는 테스트 도구.

custom_calendar는 원본을 calendar.get_events, todo.get_items 서비스로 읽는다.
여기서는 두 서비스를 가짜 처리기로 바꿔 끼워, 원본의 일정·할일과 실패를
테스트가 직접 정할 수 있게 한다.
"""
import asyncio
from datetime import date, datetime

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util


def _as_datetime(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return dt_util.start_of_local_day(value)


def _iso(value: date | datetime) -> str:
    return value.isoformat()


class FakeSources:
    """원본 엔티티의 상태와 내용을 들고 있는 가짜 원본 모음."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._events: dict[str, list[dict]] = {}
        self._items: dict[str, list[dict]] = {}
        self._failing: dict[str, str] = {}
        self._remove_when_queried: dict[str, str] = {}
        self._waits_for: dict[str, str] = {}
        self._query_started: dict[str, asyncio.Event] = {}
        self._wait_timeout = 1.0
        self.queried: list[str] = []

    async def async_install(self) -> None:
        """calendar/todo 통합을 올린 뒤 조회 서비스를 가짜로 바꾼다."""
        assert await async_setup_component(self._hass, "calendar", {})
        assert await async_setup_component(self._hass, "todo", {})
        self._hass.services.async_register(
            "calendar", "get_events", self._get_events,
            supports_response=SupportsResponse.ONLY,
        )
        self._hass.services.async_register(
            "todo", "get_items", self._get_items,
            supports_response=SupportsResponse.ONLY,
        )

    def add_calendar(self, entity_id: str, state: str = "off") -> None:
        self._events.setdefault(entity_id, [])
        self._hass.states.async_set(entity_id, state)

    def add_todo_list(self, entity_id: str, state: str = "0") -> None:
        self._items.setdefault(entity_id, [])
        self._hass.states.async_set(entity_id, state)

    def add_event(self, entity_id: str, summary: str, start, end) -> None:
        self._events[entity_id].append(
            {"summary": summary, "start": start, "end": end}
        )

    def add_item(self, entity_id: str, summary: str, due=None,
                 status: str = "needs_action", description: str | None = None) -> None:
        item = {"summary": summary, "status": status}
        if due is not None:
            item["due"] = _iso(due)
        if description is not None:
            item["description"] = description
        self._items[entity_id].append(item)

    def fail(self, entity_id: str, message: str = "원본 오류") -> None:
        """이 원본이 포함된 조회는 message로 실패한다."""
        self._failing[entity_id] = message

    def recover(self, entity_id: str) -> None:
        """이 원본의 조회가 다시 성공한다."""
        self._failing.pop(entity_id, None)

    def remove_when_queried(self, trigger_id: str, removed_id: str) -> None:
        """trigger_id를 조회하는 순간 removed_id 원본 엔티티가 HA에서 사라진다."""
        self._remove_when_queried[trigger_id] = removed_id

    def answer_only_after(self, entity_id: str, other_id: str, timeout: float = 1.0) -> None:
        """entity_id는 other_id 조회가 시작된 뒤에야 답한다. timeout 안에 시작되지 않으면 실패한다.

        원본을 차례로 조회하면 other_id 조회가 시작되지 않아 entity_id가 실패하므로,
        여러 원본을 동시에 조회하는지 확인할 때 쓴다.
        """
        self._waits_for[entity_id] = other_id
        self._wait_timeout = timeout

    def _started(self, entity_id: str) -> asyncio.Event:
        return self._query_started.setdefault(entity_id, asyncio.Event())

    async def _wait_for_others(self, entity_ids: list[str]) -> None:
        for entity_id in entity_ids:
            if entity_id in self._waits_for:
                other = self._started(self._waits_for[entity_id])
                try:
                    await asyncio.wait_for(other.wait(), self._wait_timeout)
                except TimeoutError as err:
                    raise HomeAssistantError("다른 원본 조회를 기다리다 시간 초과") from err

    def _check_call(self, call: ServiceCall) -> list[str]:
        entity_ids = list(call.data["entity_id"])
        self.queried.extend(entity_ids)
        for entity_id in entity_ids:
            self._started(entity_id).set()
        for entity_id in entity_ids:
            if entity_id in self._remove_when_queried:
                self._hass.states.async_remove(self._remove_when_queried.pop(entity_id))
        for entity_id in entity_ids:
            if entity_id in self._failing:
                raise HomeAssistantError(self._failing[entity_id])
        return entity_ids

    async def _get_events(self, call: ServiceCall) -> dict:
        start = dt_util.parse_datetime(call.data["start_date_time"])
        end = dt_util.parse_datetime(call.data["end_date_time"])
        entity_ids = self._check_call(call)
        await self._wait_for_others(entity_ids)
        response = {}
        for entity_id in entity_ids:
            events = [
                {"summary": e["summary"], "start": _iso(e["start"]), "end": _iso(e["end"])}
                for e in self._events[entity_id]
                if _as_datetime(e["start"]) < end and _as_datetime(e["end"]) > start
            ]
            response[entity_id] = {"events": events}
        return response

    async def _get_items(self, call: ServiceCall) -> dict:
        statuses = call.data["status"]
        entity_ids = self._check_call(call)
        await self._wait_for_others(entity_ids)
        return {
            entity_id: {
                "items": [i for i in self._items[entity_id] if i["status"] in statuses]
            }
            for entity_id in entity_ids
        }
