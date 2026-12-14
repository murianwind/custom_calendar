"""custom_calendar 테스트 공용 설정."""
import pytest

from .fake_sources import FakeSources


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """custom_components/custom_calendar를 불러올 수 있게 한다."""
    yield


@pytest.fixture
async def sources(hass) -> FakeSources:
    """원본 달력·할일목록 역할을 하는 가짜 서비스."""
    fake = FakeSources(hass)
    await fake.async_install()
    return fake
