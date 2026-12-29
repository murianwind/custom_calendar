"""README(영문)·README.ko.md(한국어) 구조 검증."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
EN = ROOT / "README.md"
KO = ROOT / "README.ko.md"
SERVICES_YAML = ROOT / "custom_components" / "custom_calendar" / "services.yaml"
BLOB = "https://github.com/murianwind/custom_calendar/blob/main"
LICENSE_URL = f"{BLOB}/LICENSE"


def _read(path):
    return path.read_text(encoding="utf-8")


def _services():
    """services.yaml 최상위 키(서비스 이름)."""
    return list(yaml.safe_load(_read(SERVICES_YAML)))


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


def test_license_link_is_valid_markdown_with_absolute_url():
    """HACS 화면에서는 상대 링크가 깨질 수 있어 LICENSE도 절대 URL로 연결한다."""
    for readme in (EN, KO):
        assert re.search(rf"\[[^\]]+\]\({re.escape(LICENSE_URL)}\)", _read(readme)), readme.name
    assert (ROOT / "LICENSE").is_file()


def _headings(text):
    without_code = re.sub(r"^```.*?^```", "", text, flags=re.MULTILINE | re.DOTALL)
    return re.findall(r"^(#{1,6}) (.+)$", without_code, flags=re.MULTILINE)


def test_headings_ignore_comment_lines_inside_code_blocks():
    """코드 블록 안의 '# 주석' 줄을 제목으로 잘못 읽으면 구조 비교가 오탐으로 실패한다."""
    text = "## Real heading\n\n```yaml\n# just a comment\n```\n\n## Another\n"
    assert [title for _, title in _headings(text)] == ["Real heading", "Another"]


def _emoji_of(heading):
    """제목 맨 앞 이모지(없으면 빈 문자열). 영문·한국어 절을 짝지어 비교하는 기준."""
    first = heading.split(" ", 1)[0]
    return first if not first.isascii() and not re.match(r"[가-힣\w]", first) else ""


def test_both_readmes_have_the_same_sections_in_the_same_order():
    """한쪽에만 절이 생기거나 순서가 달라지면 영문과 한국어 문서가 어긋난 것이다."""
    en = [(level, _emoji_of(title)) for level, title in _headings(_read(EN))]
    ko = [(level, _emoji_of(title)) for level, title in _headings(_read(KO))]
    assert en == ko


def _anchor(heading):
    """GitHub이 제목에서 만드는 앵커(이모지·기호 제거, 공백은 하이픈)."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def test_internal_anchor_links_point_to_existing_headings():
    for readme in (EN, KO):
        text = _read(readme)
        anchors = {_anchor(title) for _, title in _headings(text)}
        for target in re.findall(r"\]\(#([^)]+)\)", text):
            assert target in anchors, f"{readme.name}: 앵커 #{target} 에 맞는 제목이 없습니다"


def _hacs_install_section(path):
    """설치 방법의 HACS 소제목부터 다음 제목 전까지."""
    match = re.search(r"^### [^\n]*HACS[^\n]*\n(.*?)(?=^#{1,6} )", _read(path), flags=re.MULTILINE | re.DOTALL)
    assert match, f"{path.name}: HACS 설치 절이 없습니다"
    return match.group(1)


def test_hacs_install_starts_by_searching_the_default_catalog():
    """HACS 기본 목록에 있으므로 사용자 지정 저장소를 추가하지 않고 검색해서 설치한다."""
    for readme in (EN, KO):
        section = _hacs_install_section(readme)
        first_step = re.search(r"^1\. (.+)$", section, flags=re.MULTILINE).group(1)
        assert "HACS" in first_step and "`Custom Calendar`" in first_step, readme.name
        assert "Download" in section, readme.name
        assert "Custom repositories" not in section, readme.name


def test_hacs_badge_says_default():
    """HACS 기본 목록에 있으므로 배지가 사용자 지정 저장소(Custom)로 읽히면 안 된다."""
    for readme in (EN, KO):
        badge = re.search(r"\[!\[hacs_badge\]\(([^)]+)\)", _read(readme)).group(1)
        assert "HACS-Default" in badge, readme.name
