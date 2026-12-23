"""릴리스가 시험한 HA 버전을 hacs.json 최소 버전에 적는다 — Given/When/Then(BDD)

테스트 워크플로(tests.yml)가 설치된 HA 버전을 ha-tested-version notice 로 남기고,
release.yml 의 '시험한 HA 버전을 hacs.json에 기록' 단계가 이 커밋에서 성공한 pytest 검사의 기록 중
가장 낮은 버전의 그 달 .0을 hacs.json homeassistant 에 적는다(더 높은 기존 값은 그대로).
기록이 없으면 아무것도 바꾸지 않고 멈춘다. 버전 커밋에는 manifest.json 과 hacs.json 이 함께 들어간다.
인수 기준: AC-1 기록, AC-2 높은 기존 값 유지, AC-3 낮은 기존 값 올림, AC-4 기록 없으면 멈춤,
AC-5 여러 버전이면 가장 낮은 것. (설계: ha-min-version-design/design.md)
"""
import importlib.metadata
import json
import subprocess

import pytest
import yaml

from tests.test_release_workflow import (
    MANIFEST, REPO, ROOT, SHA, StepRunner, _compare_key, _hacs_at_tag_key, _job, _manifest_at_tag_key,
)

TESTS_WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
CHECKS_KEY = f"GET repos/{REPO}/commits/{SHA}/check-runs?per_page=100&filter=latest"
HACS = {"name": "Custom Calendar", "render_readme": True}


def _annotations_key(run_id):
    return f"GET repos/{REPO}/check-runs/{run_id}/annotations?per_page=100"


def _setup(runner, checks, existing=None):
    """checks: [(검사 이름, 결론, 시험 버전 또는 None)]. 다른 제목의 annotation 도 늘 함께 둔다."""
    runs = []
    for run_id, (name, conclusion, version) in enumerate(checks, start=1):
        runs.append({"id": run_id, "name": name, "status": "completed", "conclusion": conclusion})
        notes = [{"title": "Coverage", "message": "2020.1.0", "annotation_level": "warning"}]
        if version is not None:
            notes.append({"title": "ha-tested-version", "message": version, "annotation_level": "notice"})
        runner.responses[_annotations_key(run_id)] = notes
    runner.responses[CHECKS_KEY] = {"check_runs": runs}
    hacs = dict(HACS) if existing is None else {**HACS, "homeassistant": existing}
    path = runner.workdir / "hacs.json"
    path.write_text(json.dumps(hacs, indent=2) + "\n", encoding="utf-8")
    return path


def _run(runner):
    return runner.run("min_ha", SHA=SHA, GITHUB_WORKSPACE=str(ROOT))


@pytest.fixture
def runner(tmp_path):
    return StepRunner(tmp_path)


# ---------- 워크플로 구성 ----------

def test_tests_workflow_records_installed_ha_version():
    """Given 테스트 워크플로의 pytest 작업
    When 단계를 읽고 '시험한 HA 버전 기록' 단계를 실행하면
    Then 의존성을 설치한 뒤에 있고, 설치된 homeassistant 버전을 ha-tested-version notice 로 남긴다."""
    steps = yaml.safe_load(TESTS_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["pytest"]["steps"]
    names = [step.get("name") for step in steps]
    assert names.index("시험한 HA 버전 기록") > names.index("Install test dependencies"), names
    step = steps[names.index("시험한 HA 버전 기록")]
    result = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"::notice title=ha-tested-version::{importlib.metadata.version('homeassistant')}"


def test_min_ha_step_runs_after_version_bump_and_before_version_commit():
    """Given 릴리스 작업
    When 단계 순서를 읽으면
    Then 최소 HA 기록은 manifest 버전 수정 다음, 버전 커밋 만들기 전에 있고 pytest 검사를 읽는다."""
    ids = [step.get("id") for step in _job()["steps"]]
    assert ids.index("bump") < ids.index("min_ha") < ids.index("commit"), ids
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    assert workflow["env"]["TEST_CHECKS"] == "pytest"
    assert workflow["env"]["HACS_JSON"] == "hacs.json"


# ---------- 최소 버전 규칙 ----------

@pytest.mark.parametrize(
    "checks, existing, expected",
    [
        ([("pytest", "success", "2026.12.3")], None, "2026.12.0"),                # AC-1 그 달의 .0
        ([("pytest", "success", "2026.12.0")], None, "2026.12.0"),                # 이미 .0
        ([("pytest", "success", "2026.12.3")], "2027.1.0", "2027.1.0"),           # AC-2 높은 기존 값 유지
        ([("pytest", "success", "2026.12.3")], "2024.1.0", "2026.12.0"),          # AC-3 낮은 기존 값 올림
        ([("pytest", "success", "2026.12.3")], "2026.12", "2026.12"),             # 같은 달이면 기존 글자 그대로
        ([("pytest (a)", "success", "2026.11.4"), ("pytest (b)", "success", "2026.12.3")], None, "2026.11.0"),  # AC-5
        ([("pytest", "success", "2026.10.0"), ("pytest (b)", "success", "2026.9.10")], None, "2026.9.0"),       # 숫자로 비교
        ([("pytest", "success", "2026.12.3")], "latest", "2026.12.0"),            # 형식 아닌 기존 값
        ([("pytest", "success", "x"), ("pytest (b)", "success", "2026.12.3")], None, "2026.12.0"),             # 형식 아닌 기록은 건너뜀
    ],
    ids=["기록", "이미-0", "높은-기존값", "낮은-기존값", "같은-달", "매트릭스-최솟값", "두자리-달", "형식아닌-기존값", "형식아닌-기록"],
)
def test_min_version_is_written(runner, checks, existing, expected):
    """Given 이 커밋의 검사 기록과 hacs.json 기존 값
    When 최소 HA 기록 단계를 실행하면
    Then hacs.json homeassistant 가 기대값이 되고 GITHUB_OUTPUT 에 같은 값이 적힌다."""
    path = _setup(runner, checks, existing)
    result = _run(runner)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(path.read_text(encoding="utf-8"))["homeassistant"] == expected
    assert runner.outputs() == {"min_ha_version": expected}


@pytest.mark.parametrize(
    "checks",
    [
        [("pytest", "failure", "2026.12.3")],
        [("validate", "success", "2026.12.3")],
        [("pytester", "success", "2026.12.3")],
        [("pytest", "success", None)],
        [("pytest", "success", "2026.12.0b1")],
    ],
    ids=["실패한-검사", "다른-검사", "비슷한-이름", "기록-없음", "시험판만"],
)
def test_release_stops_without_tested_version(runner, checks):
    """Given 성공한 pytest 검사에 쓸 수 있는 시험 버전 기록이 없다 (AC-4)
    When 최소 HA 기록 단계를 실행하면
    Then 멈추고 hacs.json 과 GITHUB_OUTPUT 을 바꾸지 않는다."""
    path = _setup(runner, checks, "2024.1.0")
    before = path.read_text(encoding="utf-8")
    result = _run(runner)
    assert result.returncode != 0
    assert "::error::" in result.stdout
    assert path.read_text(encoding="utf-8") == before
    assert runner.outputs() == {}


def test_other_keys_and_order_are_kept(runner):
    """Given 다른 키가 있는 hacs.json
    When 최소 버전을 적으면
    Then 다른 키와 순서는 그대로이고 homeassistant 만 끝에 더해진다."""
    path = _setup(runner, [("pytest", "success", "2026.12.3")])
    assert _run(runner).returncode == 0
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert list(saved) == [*HACS, "homeassistant"]
    assert saved == {**HACS, "homeassistant": "2026.12.0"}


# ---------- 버전 커밋 ----------

def test_version_commit_contains_manifest_and_hacs_json(runner):
    """Given 버전을 고친 manifest.json 과 최소 버전을 적은 hacs.json
    When 버전 커밋 만들기 단계를 실행하면
    Then 실행한 커밋의 트리 위에 두 파일을 넣은 트리로 커밋을 만들고 그 SHA 를 출력한다."""
    hacs_text = json.dumps({**HACS, "homeassistant": "2026.12.0"}, indent=2) + "\n"
    (runner.workdir / "hacs.json").write_text(hacs_text, encoding="utf-8")
    manifest_text = (runner.workdir / MANIFEST).read_text(encoding="utf-8")
    runner.responses[f"GET repos/{REPO}/git/commits/{SHA}"] = {"tree": {"sha": "base-tree"}}
    runner.responses[f"POST repos/{REPO}/git/trees"] = {"sha": "new-tree"}
    runner.responses[f"POST repos/{REPO}/git/commits"] = {"sha": "c" * 40}

    result = runner.run("commit", SHA=SHA, VERSION="1.3.2")

    assert result.returncode == 0, result.stdout + result.stderr
    tree_call = next(call for call in runner.calls() if call["key"] == f"POST repos/{REPO}/git/trees")
    assert json.loads(tree_call["body"]) == {
        "base_tree": "base-tree",
        "tree": [
            {"path": MANIFEST, "mode": "100644", "type": "blob", "content": manifest_text},
            {"path": "hacs.json", "mode": "100644", "type": "blob", "content": hacs_text},
        ],
    }
    assert runner.outputs() == {"sha": "c" * 40}


def test_pre_release_only_asks_for_a_stable_ha(runner):
    """Given 성공한 pytest 검사의 기록이 시험판 HA(2026.12.0b1)뿐이다
    When 최소 HA 기록 단계를 실행하면
    Then 다시 실행이 아니라 정식판 HA 로 테스트하라고 안내하고 멈춘다."""
    _setup(runner, [("pytest", "success", "2026.12.0b1")], "2024.1.0")
    result = _run(runner)
    assert result.returncode != 0
    assert "정식판" in result.stdout and "다시 실행" not in result.stdout


# ---------- 복구 PR 과 바뀐 내용 확인 ----------

def _changes_since_tag(runner, hacs_at_tag, hacs_now, files=(MANIFEST, "hacs.json")):
    """지난 릴리스(v1.3.0, 그 태그의 hacs.json 은 hacs_at_tag) 뒤 files 만 바뀌었고 지금 hacs.json 은 hacs_now 다.
    manifest.json 은 version 말고 같다."""
    runner.responses[_compare_key("v1.3.0")] = {"files": [{"filename": name} for name in files]}
    manifest = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
    runner.responses[_manifest_at_tag_key("v1.3.0")] = json.dumps(manifest | {"version": "1.2.9"})
    runner.responses[_hacs_at_tag_key("v1.3.0")] = json.dumps(hacs_at_tag)
    (runner.workdir / "hacs.json").write_text(json.dumps(hacs_now, indent=2) + "\n", encoding="utf-8")
    return runner.run("changes", SHA=SHA, PREV_TAG="v1.3.0")


@pytest.mark.parametrize(
    "at_tag, now, files, stops",
    [
        # 복구 PR: 태그의 버전 커밋과 같은 값(manifest version, hacs.json homeassistant)을 main 에 넣었다
        ({**HACS, "homeassistant": "2026.12.0"}, {**HACS, "homeassistant": "2026.12.0"}, (MANIFEST, "hacs.json"), True),
        # main 옮기기만 실패: 바뀐 파일이 없고 main 의 hacs.json 에는 아직 값이 없다
        ({**HACS, "homeassistant": "2026.12.0"}, dict(HACS), (), True),
        # main 옮기기만 실패: main 의 값이 태그보다 낮다
        ({**HACS, "homeassistant": "2026.12.0"}, {**HACS, "homeassistant": "2026.11.0"}, (), True),
        # 최소 HA 만 손으로 지난 릴리스보다 올렸다(코드 변경 없이 낮은 HA 업데이트 막기)
        ({**HACS, "homeassistant": "2026.11.0"}, {**HACS, "homeassistant": "2026.12.0"}, ("hacs.json",), False),
        # 지난 릴리스엔 값이 없었는데 손으로 넣었다
        (dict(HACS), {**HACS, "homeassistant": "2026.12.0"}, ("hacs.json",), False),
        # homeassistant 말고 다른 값(name)도 바뀌었다
        ({**HACS, "homeassistant": "2026.12.0"}, {**HACS, "name": "Calendar", "homeassistant": "2026.12.0"},
         (MANIFEST, "hacs.json"), False),
    ],
    ids=["복구-PR", "main-이동만-실패-값없음", "main-이동만-실패-낮은값", "최소HA만-올림", "최소HA-처음-넣음", "다른-값-바뀜"],
)
def test_hacs_json_change_counts_only_when_meaningful(runner, at_tag, now, files, stops):
    """Given 지난 릴리스 뒤 manifest.json·hacs.json 만 바뀌었거나 바뀐 파일이 없다
    When 바뀐 내용 확인 단계를 실행하면
    Then 복구 PR·main 옮기기 실패처럼 같은 내용이면 멈추고, 최소 HA 를 올렸거나 다른 값이 바뀌었으면 통과한다."""
    result = _changes_since_tag(runner, at_tag, now, files)
    if stops:
        assert result.returncode != 0
        assert "바뀐 내용이 없습니다" in result.stdout
    else:
        assert result.returncode == 0, result.stdout + result.stderr


def test_main_move_failure_asks_to_update_hacs_json_too(runner):
    """Given main 이 그 사이 바뀌어 빨리 감기가 안 된다
    When main 옮기기 단계를 실행하면
    Then 버전 PR 에서 hacs.json 의 homeassistant 도 함께 바꾸라고 알려 준다."""
    runner.responses[f"PATCH repos/{REPO}/git/refs/heads/main"] = {"__status__": 1}
    result = runner.run("move_main", TARGET="b" * 40, TAG="v1.3.1", MIN_HA="2026.12.0")
    assert result.returncode != 0
    assert "hacs.json 의 homeassistant 도 2026.12.0 으로 바꾸세요" in result.stdout
