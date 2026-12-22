"""CI 워크플로 공급망 검증: 브랜치를 따라가던 외부 액션은 커밋으로 고정한다(#17)."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"
HASSFEST_ACTION = "home-assistant/actions/hassfest"
# 공식 안내가 움직이는 브랜치(@master, @main) 참조를 쓰는 외부 액션: 커밋으로 고정해 둔다.
BRANCH_TRACKING_ACTIONS = [HASSFEST_ACTION, "hacs/action"]
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def _refs_in(workflow, action):
    """워크플로 하나에서 지정한 액션의 @ 뒤 참조 목록(빈 파일은 None으로 읽힌다)."""
    refs = []
    for job in (workflow or {}).get("jobs", {}).values():
        for step in job.get("steps", []):
            name, _, ref = step.get("uses", "").partition("@")
            if name == action:
                refs.append(ref)
    return refs


def _action_refs(action):
    """모든 워크플로에서 지정한 액션의 @ 뒤 참조 목록."""
    return [
        ref
        for path in WORKFLOWS.glob("*.yml")
        for ref in _refs_in(yaml.safe_load(path.read_text(encoding="utf-8")), action)
    ]


def test_local_or_unversioned_actions_are_skipped():
    """Given 로컬 액션(./)이나 @ 없는 uses, uses 없는 run 스텝이 섞인 워크플로
    When hassfest 참조를 찾으면
    Then 예외 없이 건너뛰고 hassfest 참조만 돌려준다."""
    workflow = {
        "jobs": {
            "check": {
                "steps": [
                    {"uses": "./.github/actions/local"},
                    {"uses": "docker://alpine"},
                    {"run": "echo hi"},
                    {"uses": f"{HASSFEST_ACTION}@{'a' * 40}"},
                ]
            }
        }
    }
    assert _refs_in(workflow, HASSFEST_ACTION) == ["a" * 40]


@pytest.mark.parametrize("action", BRANCH_TRACKING_ACTIONS)
def test_branch_tracking_action_is_pinned_to_full_commit_sha(action):
    """Given hassfest·HACS 검증 워크플로
    When 각 액션의 참조를 읽으면
    Then 브랜치(@master, @main)가 아닌 40자 커밋 SHA로 고정돼 있어야 한다."""
    refs = _action_refs(action)
    assert refs, f"{action} 액션을 쓰는 워크플로가 없다"
    assert all(FULL_SHA.match(ref) for ref in refs), f"고정되지 않은 참조: {refs}"


def test_dependabot_updates_github_actions():
    """Given 커밋으로 고정한 액션
    When Dependabot 설정을 읽으면
    Then github-actions 생태계를 정기적으로 갱신해야 한다(고정한 커밋이 낡지 않게)."""
    assert DEPENDABOT.is_file(), ".github/dependabot.yml이 없다"
    config = yaml.safe_load(DEPENDABOT.read_text(encoding="utf-8"))
    ecosystems = {
        update["package-ecosystem"]: update for update in config.get("updates", [])
    }
    assert "github-actions" in ecosystems
    assert ecosystems["github-actions"].get("schedule", {}).get("interval")


def test_empty_workflow_file_yields_no_refs():
    """Given 비어 있거나 주석만 있는 워크플로 파일(yaml.safe_load가 None을 돌려줌)
    When 액션 참조를 찾으면
    Then 예외 없이 빈 목록을 돌려준다."""
    assert _refs_in(yaml.safe_load("# 주석만 있음\n"), HASSFEST_ACTION) == []


REQUIREMENTS_TEST = ROOT / "requirements_test.txt"
TESTS_WORKFLOW = WORKFLOWS / "tests.yml"
HA_TEST_PLUGIN = "pytest-homeassistant"
# 공식 pytest-homeassistant가 요구하는 가장 낮은 Python
MIN_TEST_PYTHON = (3, 14)


PYTHON_VERSION = re.compile(r"^(\d+)\.(\d+)(\.\d+)?$")


def _find_requirement(name, lines):
    """요구 줄 목록에서 이름이 name인 줄(주석 제외, [추가 묶음] 표기 허용)을 찾는다."""
    pattern = re.compile(rf"^{re.escape(name)}(\[[^\]]*\])?\s*([<>=!~].*)?$")
    for raw in lines:
        line = raw.split("#", 1)[0].strip()
        if pattern.match(line):
            return line
    return None


def _requirement_line(name):
    """requirements_test.txt에서 이름이 name인 줄을 찾는다."""
    return _find_requirement(name, REQUIREMENTS_TEST.read_text(encoding="utf-8").splitlines())


def _python_major_minor(version):
    """python-version 값("3.14", "3.14.2")을 (주, 부) 버전으로 읽는다."""
    match = PYTHON_VERSION.match(version)
    assert match, f"python-version을 숫자 버전으로 읽을 수 없다: {version}"
    return int(match.group(1)), int(match.group(2))


def test_tests_follow_latest_home_assistant():
    """Given 테스트 의존성 목록
    When HA 테스트 도구 줄을 읽으면
    Then 공식 pytest-homeassistant를 하한(>=)만으로 받아 상한 없이 최신 HA로 테스트해야 한다."""
    line = _requirement_line(HA_TEST_PLUGIN)
    assert line, f"{HA_TEST_PLUGIN}이 requirements_test.txt에 없다"
    assert ">=" in line, f"하한이 없다: {line}"
    assert not re.search(r"<|==|~=", line), f"상한이나 고정이 있다: {line}"
    assert _requirement_line("pytest-homeassistant-custom-component") is None


def test_tests_workflow_uses_python_for_latest_home_assistant():
    """Given 테스트 워크플로
    When setup-python의 python-version을 읽으면
    Then 최신 HA 테스트 도구가 요구하는 Python 이상이어야 한다."""
    workflow = yaml.safe_load(TESTS_WORKFLOW.read_text(encoding="utf-8"))
    versions = [
        str(step["with"]["python-version"])
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "python-version" in step.get("with", {})
    ]
    assert versions, "python-version을 정한 단계가 없다"
    for version in versions:
        assert _python_major_minor(version) >= MIN_TEST_PYTHON, version


@pytest.mark.parametrize(
    "line",
    ["pytest-homeassistant>=2026.12.0", "pytest-homeassistant[bluetooth]>=2026.12.0  # 주석"],
)
def test_requirement_line_matches_with_or_without_extras(line):
    """Given 추가 묶음([bluetooth]) 표기가 있거나 없는 요구 줄
    When 이름으로 줄을 찾으면
    Then 주석을 뺀 그 줄을 돌려주고, 이름이 앞부분만 같은 다른 패키지는 고르지 않는다."""
    lines = ["pytest-homeassistant-custom-component==0.13.316", line]
    assert _find_requirement(HA_TEST_PLUGIN, lines) == line.split("#", 1)[0].strip()


@pytest.mark.parametrize("version, expected", [("3.14", (3, 14)), ("3.14.2", (3, 14))])
def test_python_version_is_read_as_major_minor(version, expected):
    """Given "3.14"나 "3.14.2" 형식의 python-version
    When 버전을 읽으면
    Then (주, 부) 버전으로 비교할 수 있다."""
    assert _python_major_minor(version) == expected


@pytest.mark.parametrize("version", ["${{ matrix.python }}", "3.x"])
def test_unreadable_python_version_fails_with_clear_message(version):
    """Given 표현식이나 3.x처럼 숫자로 읽을 수 없는 python-version
    When 버전을 읽으면
    Then ValueError가 아니라 어떤 값을 읽지 못했는지 알려 주는 실패가 난다."""
    with pytest.raises(AssertionError, match="python-version"):
        _python_major_minor(version)


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_every_workflow_limits_github_token_permissions(path):
    """Given 저장소의 워크플로 파일
    When 최상위 설정을 읽으면
    Then permissions를 선언해 GITHUB_TOKEN이 저장소 기본 권한(쓰기일 수 있음)으로 발급되지 않아야 한다."""
    workflow = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    assert "permissions" in workflow, f"{path.name}에 최상위 permissions 선언이 없다"
    permissions = workflow["permissions"]
    assert permissions in ({}, None) or isinstance(permissions, dict), permissions
    assert "write" not in (permissions or {}).values(), f"{path.name}에 쓰기 권한이 있다: {permissions}"
