"""번역 파일 구조 검증 (커스텀 통합은 strings.json 대신 translations/ 를 쓴다)."""
import json
import re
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


def _leaves(node, prefix=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaves(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip("."), node


def test_korean_and_english_have_same_keys():
    """한국어와 영어의 키가 서로 같아야 한다(어느 쪽이 빠졌는지 바로 보이게 따로 비교)."""
    en, ko = set(_keys(_load("en"))), set(_keys(_load("ko")))
    assert not en - ko, f"ko.json에 없는 키: {sorted(en - ko)}"
    assert not ko - en, f"en.json에 없는 키: {sorted(ko - en)}"


def test_placeholders_match_between_languages():
    """{max_days} 같은 자리표시자가 언어별로 같아야 한다."""
    en, ko = dict(_leaves(_load("en"))), dict(_leaves(_load("ko")))
    mismatched = {
        key: (sorted(re.findall(r"{(\w+)}", en[key])), sorted(re.findall(r"{(\w+)}", ko[key])))
        for key in en.keys() & ko.keys()
        if set(re.findall(r"{(\w+)}", en[key])) != set(re.findall(r"{(\w+)}", ko[key]))
    }
    assert not mismatched, f"자리표시자 불일치: {mismatched}"


def test_strings_json_is_not_used():
    """커스텀 통합은 strings.json 을 쓰지 않는다."""
    assert not (COMPONENT / "strings.json").exists()
