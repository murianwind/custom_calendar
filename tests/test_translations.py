"""번역 파일 구조 검증 (커스텀 통합은 strings.json 대신 translations/ 를 쓴다)."""
import json
from pathlib import Path

COMPONENT = Path(__file__).parent.parent / "custom_components" / "custom_calendar"
TRANSLATIONS = COMPONENT / "translations"


def _load(lang):
    return json.loads((TRANSLATIONS / f"{lang}.json").read_text(encoding="utf-8"))


def _keys(node, prefix=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _keys(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip(".")


def test_english_translation_exists():
    """기본 언어(영어) 번역 파일이 있어야 한다."""
    assert (TRANSLATIONS / "en.json").is_file()


def test_korean_and_english_have_same_keys():
    """한국어와 영어의 키가 서로 같아야 한다."""
    assert set(_keys(_load("en"))) == set(_keys(_load("ko")))


def test_strings_json_is_not_used():
    """커스텀 통합은 strings.json 을 쓰지 않는다."""
    assert not (COMPONENT / "strings.json").exists()
