"""README(영문)·README.ko.md(한국어) 구조 검증."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
EN = ROOT / "README.md"
KO = ROOT / "README.ko.md"
SERVICES_YAML = ROOT / "custom_components" / "custom_calendar" / "services.yaml"
BLOB = "https://github.com/murianwind/custom_calendar/blob/main"


def _read(path):
    return path.read_text(encoding="utf-8")


def _services():
    """services.yaml 최상위 키(서비스 이름)."""
    return re.findall(r"^([a-z_]+):\s*$", _read(SERVICES_YAML), flags=re.MULTILINE)


def test_both_readmes_exist():
    assert EN.is_file() and KO.is_file()


def test_english_readme_is_english_and_korean_readme_is_korean():
    """HACS 화면에 보이는 README.md는 영어, README.ko.md는 한국어여야 한다."""
    english_text = re.sub(r"\[한국어\]\([^)]*\)", "", _read(EN))  # 한국어 판 링크의 라벨은 허용
    assert not re.search(r"[가-힣]", english_text)
    assert len(re.findall(r"[가-힣]", _read(KO))) > 200


def test_readmes_link_to_each_other_with_absolute_urls():
    """HACS 화면에서는 상대 링크가 깨질 수 있어 절대 URL로 서로 연결한다."""
    assert f"{BLOB}/README.ko.md" in _read(EN)
    assert f"{BLOB}/README.md" in _read(KO)


def test_every_service_is_documented_in_both_readmes():
    services = _services()
    assert services, "services.yaml에서 서비스를 찾지 못했습니다"
    for service in services:
        for readme in (EN, KO):
            assert f"custom_calendar.{service}" in _read(readme), f"{readme.name}에 {service} 설명이 없습니다"


def test_todo_support_is_documented_in_both_readmes():
    assert re.search(r"to-do", _read(EN), re.IGNORECASE)
    assert "할일" in _read(KO)
    for readme in (EN, KO):
        assert "✅" in _read(readme)


def test_license_link_points_to_existing_file():
    for readme in (EN, KO):
        assert "(LICENSE)" in _read(readme)
    assert (ROOT / "LICENSE").is_file()
