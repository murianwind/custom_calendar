"""CI 워크플로 공급망 검증: 외부 액션은 움직이는 브랜치가 아닌 커밋으로 고정한다(#17)."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"
HASSFEST_ACTION = "home-assistant/actions/hassfest"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def _action_refs(action):
    """모든 워크플로에서 지정한 액션의 @ 뒤 참조 목록."""
    refs = []
    for path in WORKFLOWS.glob("*.yml"):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job in workflow.get("jobs", {}).values():
            for step in job.get("steps", []):
                name, _, ref = step.get("uses", "").partition("@")
                if name == action:
                    refs.append(ref)
    return refs


def test_hassfest_action_is_pinned_to_full_commit_sha():
    """Given hassfest 검증 워크플로
    When hassfest 액션 참조를 읽으면
    Then 브랜치(@master)가 아닌 40자 커밋 SHA로 고정돼 있어야 한다."""
    refs = _action_refs(HASSFEST_ACTION)
    assert refs, "hassfest 액션을 쓰는 워크플로가 없다"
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
