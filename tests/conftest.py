"""custom_calendar 테스트 공용 설정."""
import pytest

from .fake_sources import FakeSources


@pytest.fixture
async def sources(hass) -> FakeSources:
    """원본 달력·할일목록 역할을 하는 가짜 서비스."""
    fake = FakeSources(hass)
    await fake.async_install()
    return fake
