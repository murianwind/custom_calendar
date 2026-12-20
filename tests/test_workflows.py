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
