"""릴리스 워크플로(.github/workflows/release.yml) 시나리오.

워크플로의 각 단계 스크립트를 가짜 gh 명령으로 실제 실행해 동작을 확인한다.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
RELEASE = WORKFLOWS / "release.yml"
MANIFEST = "custom_components/custom_calendar/manifest.json"
REPO = "murianwind/custom_calendar"
SHA = "a" * 40
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SEPARATOR = "-----"


def _workflow():
    return yaml.safe_load(RELEASE.read_text(encoding="utf-8"))


def _job():
    return _workflow()["jobs"]["release"]


def _step(step_id):
    for step in _job()["steps"]:
        if step.get("id") == step_id:
            return step
    raise AssertionError(f"id가 {step_id}인 단계가 없다")


def _triggers():
    # PyYAML은 on 을 True 로 읽는다
    workflow = _workflow()
    return workflow.get("on", workflow.get(True))


def _release_list(*releases):
    """(태그, draft, prerelease) 목록을 releases API 응답으로 만든다."""
    return [{"tag_name": tag, "draft": draft, "prerelease": pre} for tag, draft, pre in releases]


class StepRunner:
    """단계 하나를 bash -eo pipefail 로 실행한다. gh 는 가짜로 바꾼다."""

    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.fake_dir = tmp_path / "gh"
        self.fake_dir.mkdir()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{ROOT / "tests" / "fake_gh.py"}" "$@"\n')
        gh.chmod(0o755)
        self.workdir = tmp_path / "repo"
        (self.workdir / MANIFEST).parent.mkdir(parents=True)
        shutil.copy(ROOT / MANIFEST, self.workdir / MANIFEST)
        shutil.copy(ROOT / "hacs.json", self.workdir / "hacs.json")
        self.runner_temp = tmp_path / "runner_temp"
        self.runner_temp.mkdir()
        self.output = tmp_path / "github_output"
        self.output.write_text("")
        self.responses = {}

    def set_manifest_version(self, version):
        """복사한 manifest 의 version 을 저장소의 지금 버전과 상관없이 정한다."""
        path = self.workdir / MANIFEST
        text, count = re.subn(
            r'("version"\s*:\s*")[^"]*(")', rf"\g<1>{version}\g<2>", path.read_text(encoding="utf-8"))
        assert count == 1, "manifest 에 version 이 하나가 아니다"
        path.write_text(text, encoding="utf-8")

    def run(self, step_id, **env):
        (self.fake_dir / "responses.json").write_text(json.dumps(self.responses))
        script = _step(step_id)["run"]
        full_env = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_GH_DIR": str(self.fake_dir),
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_STEP_SUMMARY": str(self.tmp / "summary"),
            "RUNNER_TEMP": str(self.runner_temp),
            **_workflow()["env"],
            **env,
        }
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
            cwd=self.workdir, env=full_env, capture_output=True, text=True,
        )

    def outputs(self):
        return dict(line.split("=", 1) for line in self.output.read_text().splitlines() if "=" in line)

    def calls(self):
        log = self.fake_dir / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def runner(tmp_path):
    return StepRunner(tmp_path)


RELEASES_KEY = f"GET repos/{REPO}/releases?per_page=100"


# ---------- 워크플로 구성 ----------

def test_release_runs_only_by_hand_with_bump_title_and_two_notes():
    """Given 릴리스 워크플로
    When 실행 조건과 입력값을 읽으면
    Then 수동 실행만 받고, 올릴 단위(patch·minor·major), 영문 제목, 영문·한글 노트를 입력받는다."""
    triggers = _triggers()
    assert list(triggers) == ["workflow_dispatch"]
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["bump"]["type"] == "choice"
    assert inputs["bump"]["options"] == ["patch", "minor", "major"]
    assert inputs["bump"]["default"] == "patch"
    assert inputs["title"]["required"] is False
    assert inputs["notes_en"]["required"] is True
    assert inputs["notes_ko"]["required"] is True


def test_release_job_runs_only_on_main_with_least_permissions():
    """Given 릴리스 작업
    When 실행 조건과 권한을 읽으면
    Then main 에서만 돌고, 쓰기는 contents 하나만 받는다(검사 결과는 읽기만)."""
    job = _job()
    assert "refs/heads/main" in job["if"]
    assert job["permissions"] == {"contents": "write", "checks": "read"}
    assert _workflow()["permissions"] == {}


def test_required_checks_are_every_other_workflow_job():
    """Given 다른 워크플로(pytest, hassfest, HACS)의 작업
    When 릴리스 워크플로의 필수 검사 목록을 읽으면
    Then 다른 워크플로의 작업 이름이 빠짐없이, 더도 덜도 없이 들어 있다."""
    other_jobs = set()
    for path in WORKFLOWS.glob("*.yml"):
        if path == RELEASE:
            continue
        other_jobs |= set((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("jobs", {}))
    assert set(_workflow()["env"]["REQUIRED_CHECKS"].split()) == other_jobs
    assert other_jobs == {"pytest", "validate", "validate-hacs"}


def test_manifest_path_points_to_the_integration_manifest():
    """Given 릴리스 워크플로의 MANIFEST 경로
    When 그 파일을 읽으면
    Then X.Y.Z 형식의 version 이 있는 통합의 manifest.json 이다."""
    path = ROOT / _workflow()["env"]["MANIFEST"]
    version = json.loads(path.read_text(encoding="utf-8"))["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)


def test_release_actions_are_pinned_and_leave_no_credentials():
    """Given 릴리스 작업의 외부 액션
    When 참조를 읽으면
    Then 40자 커밋 SHA 로 고정돼 있고, checkout 은 자격 증명을 남기지 않는다."""
    uses_steps = [step for step in _job()["steps"] if "uses" in step]
    assert uses_steps
    for step in uses_steps:
        _, _, ref = step["uses"].partition("@")
        assert FULL_SHA.match(ref), step["uses"]
    checkout = next(step for step in uses_steps if step["uses"].startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False


def test_release_needs_no_repository_secret():
    """Given main 에 보호 규칙이 없는 저장소
    When 릴리스 워크플로를 읽으면
    Then 저장소 시크릿 없이 기본 토큰만 쓴다."""
    assert "secrets." not in RELEASE.read_text(encoding="utf-8")
    assert _step("move_main")["env"]["GH_TOKEN"] == "${{ github.token }}"


# ---------- 입력 확인 ----------

@pytest.mark.parametrize(
    "notes_en, notes_ko",
    [("", "한글"), ("English", ""), ("  \n ", "한글"), ("English", " \t")],
    ids=["영문 없음", "한글 없음", "영문 공백만", "한글 공백만"],
)
def test_release_stops_when_either_note_is_blank(runner, notes_en, notes_ko):
    """Given 영문이나 한글 노트 중 하나가 비었거나 공백만 있다
    When 입력 확인 단계를 실행하면
    Then 아무것도 바꾸지 않고 멈춘다."""
    result = runner.run("inputs", NOTES_EN=notes_en, NOTES_KO=notes_ko)
    assert result.returncode != 0
    assert runner.calls() == []


def test_release_continues_when_both_notes_are_given(runner):
    """Given 영문과 한글 노트가 모두 있다
    When 입력 확인 단계를 실행하면
    Then 통과한다."""
    assert runner.run("inputs", NOTES_EN="- Fixed", NOTES_KO="- 수정").returncode == 0


# ---------- 새 버전 ----------

@pytest.mark.parametrize(
    "releases, manifest, bump, expected",
    [
        ([("v1.3.0", False, False)], "1.3.0", "patch", "1.3.1"),
        ([("v1.3.0", False, False)], "1.3.0", "minor", "1.4.0"),
        ([("v1.3.0", False, False)], "1.3.0", "major", "2.0.0"),
        ([("v1.2.1", False, False), ("v1.3.0", False, False), ("v1.0.3", False, False)], "1.3.0", "patch", "1.3.1"),
        ([("v1.3.0", False, False), ("v1.9.0", True, False), ("v1.8.0", False, True), ("nightly", False, False)],
         "1.3.0", "patch", "1.3.1"),
        ([("v1.3.0", False, False)], "1.4.0", "patch", "1.4.1"),
        ([("v1.10.0", False, False), ("v1.9.0", False, False)], "1.9.0", "patch", "1.10.1"),
        ([], "1.3.0", "patch", "1.3.1"),
    ],
    ids=["patch", "minor", "major", "만든 순서와 버전 순서가 다름", "초안·시험판·형식 밖 태그 제외",
         "manifest가 더 높음", "두 자리 버전", "릴리스 없음"],
)
def test_new_version_is_bumped_from_the_higher_of_release_and_manifest(runner, releases, manifest, bump, expected):
    """Given 지난 릴리스 목록과 manifest 버전
    When 고른 단위로 새 버전을 정하면
    Then 지난 릴리스와 manifest 중 높은 버전에서 올리고, 태그는 v<새 버전>이다."""
    runner.responses[RELEASES_KEY] = _release_list(*releases)
    runner.set_manifest_version(manifest)
    result = runner.run("version", BUMP=bump)
    assert result.returncode == 0, result.stderr
    outputs = runner.outputs()
    assert outputs["version"] == expected
    assert outputs["tag"] == f"v{expected}"
    assert outputs["old_version"] == manifest


@pytest.mark.parametrize("manifest, bump", [("1.3", "patch"), ("1.3.0", "huge")], ids=["버전 형식 틀림", "단위 틀림"])
def test_new_version_stops_on_bad_manifest_or_bump(runner, manifest, bump):
    """Given manifest 버전이 X.Y.Z 가 아니거나 올릴 단위가 틀렸다
    When 새 버전을 정하면
    Then 멈춘다."""
    runner.responses[RELEASES_KEY] = _release_list(("v1.3.0", False, False))
    runner.set_manifest_version(manifest)
    assert runner.run("version", BUMP=bump).returncode != 0


# ---------- 바뀐 내용 ----------

def _compare_key(prev_tag):
    return f"GET repos/{REPO}/compare/{prev_tag}...{SHA}"


def _manifest_at_tag_key(prev_tag):
    return f"GET repos/{REPO}/contents/{MANIFEST}?ref={prev_tag}"


def _hacs_at_tag_key(prev_tag):
    return f"GET repos/{REPO}/contents/hacs.json?ref={prev_tag}"


def _same_hacs_at_tag(runner, prev_tag):
    """지난 릴리스의 hacs.json 이 지금과 같다(릴리스가 고치는 homeassistant 말고)."""
    runner.responses[_hacs_at_tag_key(prev_tag)] = (ROOT / "hacs.json").read_text(encoding="utf-8")


def test_release_continues_when_code_changed_since_last_release(runner):
    """Given 지난 릴리스 뒤 manifest 말고 다른 파일이 바뀌었다
    When 바뀐 내용 확인 단계를 실행하면
    Then 통과한다."""
    runner.responses[_compare_key("v1.3.0")] = {"files": [{"filename": "custom_components/custom_calendar/calendar.py"}]}
    assert runner.run("changes", SHA=SHA, PREV_TAG="v1.3.0").returncode == 0


def test_release_stops_when_only_manifest_version_changed(runner):
    """Given 지난 릴리스 뒤 manifest 의 version 말고는 바뀐 것이 없다
    When 바뀐 내용 확인 단계를 실행하면
    Then 같은 내용으로 다시 릴리스하지 않고 멈춘다."""
    runner.responses[_compare_key("v1.3.0")] = {"files": [{"filename": MANIFEST}]}
    previous = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8")) | {"version": "1.2.9"}
    runner.responses[_manifest_at_tag_key("v1.3.0")] = json.dumps(previous)
    _same_hacs_at_tag(runner, "v1.3.0")
    result = runner.run("changes", SHA=SHA, PREV_TAG="v1.3.0")
    assert result.returncode != 0
    assert "바뀐 내용이 없습니다" in result.stdout


def test_release_continues_when_other_manifest_fields_changed(runner):
    """Given 지난 릴리스 뒤 manifest 의 version 말고 다른 값(requirements 등)이 바뀌었다
    When 바뀐 내용 확인 단계를 실행하면
    Then 통과한다."""
    runner.responses[_compare_key("v1.3.0")] = {"files": [{"filename": MANIFEST}]}
    previous = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8")) | {"requirements": ["x==1"]}
    runner.responses[_manifest_at_tag_key("v1.3.0")] = json.dumps(previous)
    _same_hacs_at_tag(runner, "v1.3.0")
    result = runner.run("changes", SHA=SHA, PREV_TAG="v1.3.0")
    assert result.returncode == 0, result.stdout + result.stderr


def test_first_release_skips_change_check(runner):
    """Given 지난 릴리스가 없다
    When 바뀐 내용 확인 단계를 실행하면
    Then 비교 없이 통과한다."""
    assert runner.run("changes", SHA=SHA, PREV_TAG="").returncode == 0
    assert runner.calls() == []


# ---------- 같은 태그 ----------

def test_release_stops_when_tag_already_exists(runner):
    """Given 새 태그와 같은 이름의 태그가 이미 있다
    When 태그 확인 단계를 실행하면
    Then 멈춘다(v1.3.10 처럼 앞부분만 같은 태그는 상관없다)."""
    key = f"GET repos/{REPO}/git/matching-refs/tags/v1.3.1"
    runner.responses[key] = [{"ref": "refs/tags/v1.3.1"}, {"ref": "refs/tags/v1.3.10"}]
    assert runner.run("tag", TAG="v1.3.1").returncode != 0


def test_release_continues_when_only_longer_tag_exists(runner):
    """Given 앞부분만 같은 태그(v1.3.10)만 있다
    When 태그 확인 단계를 실행하면
    Then 통과한다."""
    key = f"GET repos/{REPO}/git/matching-refs/tags/v1.3.1"
    runner.responses[key] = [{"ref": "refs/tags/v1.3.10"}]
    assert runner.run("tag", TAG="v1.3.1").returncode == 0


# ---------- 검사 결과 ----------

CHECKS_KEY = f"GET repos/{REPO}/commits/{SHA}/check-runs?per_page=100&filter=latest"


def _check(name, conclusion="success", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion}


def _checks(*runs):
    return {"check_runs": list(runs)}


def test_release_continues_when_every_check_passed(runner):
    """Given 실행한 커밋에서 pytest·hassfest·HACS 검사가 모두 성공했고, 지금 도는 릴리스 작업은 진행 중이다
    When 검사 확인 단계를 실행하면
    Then 통과한다."""
    runner.responses[CHECKS_KEY] = _checks(
        _check("pytest"), _check("validate"), _check("validate-hacs"), _check("release", None, "in_progress"))
    result = runner.run("checks", SHA=SHA, SELF="release")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "runs",
    [
        (_check("pytest"), _check("validate")),
        (_check("pytest"), _check("validate"), _check("validate-hacs", "skipped")),
        (_check("pytest", "failure"), _check("validate"), _check("validate-hacs")),
        (_check("pytest"), _check("validate"), _check("validate-hacs"), _check("other", None, "in_progress")),
        (_check("pytest"), _check("validate"), _check("validate-hacs"), _check("other", "failure")),
    ],
    ids=["HACS 검사 없음", "필수 검사 건너뜀", "pytest 실패", "다른 검사 진행 중", "다른 검사 실패"],
)
def test_release_stops_when_a_check_did_not_pass(runner, runs):
    """Given 필수 검사가 없거나 성공하지 않았거나, 다른 검사가 실패·진행 중이다
    When 검사 확인 단계를 실행하면
    Then 멈춘다."""
    runner.responses[CHECKS_KEY] = _checks(*runs)
    assert runner.run("checks", SHA=SHA, SELF="release").returncode != 0


# ---------- 버전 수정 ----------

def test_manifest_version_is_the_only_change(runner):
    """Given manifest 버전 1.3.0
    When 1.3.1 로 버전을 수정하면
    Then version 값만 바뀌고 나머지 글자는 그대로다."""
    runner.set_manifest_version("1.3.0")
    before = (runner.workdir / MANIFEST).read_text(encoding="utf-8")
    result = runner.run("bump", OLD_VERSION="1.3.0", VERSION="1.3.1")
    assert result.returncode == 0, result.stderr
    after = (runner.workdir / MANIFEST).read_text(encoding="utf-8")
    assert after == before.replace('"version": "1.3.0"', '"version": "1.3.1"')


# ---------- 릴리스 ----------

def _release_call(runner):
    calls = [call for call in runner.calls() if call["cmd"] == "release create"]
    assert len(calls) == 1, runner.calls()
    return calls[0]


def _arg(call, name):
    return call["args"][call["args"].index(name) + 1]


def test_release_has_english_title_and_bilingual_notes(runner):
    """Given 영문 제목, 영문 노트, 한글 노트
    When 릴리스를 만들면
    Then 제목은 "v<버전> - 제목", 본문은 영문, 구분선, 한글 순서이고, 버전 커밋을 대상으로 한다."""
    target = "b" * 40
    result = runner.run(
        "release", TAG="v1.3.1", TARGET=target, TITLE_SUFFIX="Configure screen fixes",
        NOTES_EN="- Fixed\nLine one.", NOTES_KO="- 수정\n첫 줄.")
    assert result.returncode == 0, result.stderr
    call = _release_call(runner)
    assert call["args"][0] == "v1.3.1"
    assert _arg(call, "--title") == "v1.3.1 - Configure screen fixes"
    assert _arg(call, "--target") == target
    assert call["notes"] == f"- Fixed\nLine one.\n\n{SEPARATOR}\n\n- 수정\n첫 줄.\n"
    assert "--generate-notes" not in call["args"]


def test_release_title_is_version_only_without_title(runner):
    """Given 제목을 비웠다
    When 릴리스를 만들면
    Then 제목은 버전만이다."""
    result = runner.run("release", TAG="v1.3.1", TARGET="b" * 40, TITLE_SUFFIX="", NOTES_EN="en", NOTES_KO="ko")
    assert result.returncode == 0, result.stderr
    assert _arg(_release_call(runner), "--title") == "v1.3.1"


# ---------- 설치용 zip ----------

COMPONENT = ROOT / "custom_components" / "custom_calendar"
ASSET = "custom_calendar.zip"


def _copy_component(runner):
    """통합 폴더 전체와, zip 에 들어가면 안 되는 캐시 파일을 작업 공간에 둔다."""
    target = runner.workdir / "custom_components" / "custom_calendar"
    shutil.copytree(COMPONENT, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    (target / "__pycache__").mkdir()
    (target / "__pycache__" / "calendar.cpython-314.pyc").write_bytes(b"cache")
    (target / "stray.pyc").write_bytes(b"cache")
    return target


def _package(runner):
    result = runner.run("package")
    assert result.returncode == 0, result.stdout + result.stderr
    return runner.runner_temp / ASSET


def test_release_attaches_the_zip(runner):
    """Given 설치용 zip 을 만들었다
    When 릴리스를 만들면
    Then 릴리스를 만드는 같은 명령으로 custom_calendar.zip 을 첨부한다."""
    _copy_component(runner)
    archive = _package(runner)
    result = runner.run("release", TAG="v1.3.1", TARGET="b" * 40, TITLE_SUFFIX="", NOTES_EN="en", NOTES_KO="ko")
    assert result.returncode == 0, result.stderr
    assert _release_call(runner)["args"][:2] == ["v1.3.1", str(archive)]
    assert archive.is_file()


def test_zip_holds_the_integration_files_at_the_top_level(runner):
    """Given 캐시 파일이 섞인 통합 폴더
    When 설치용 zip 을 만들면
    Then 통합 파일이 zip 최상위에 있고, custom_components 경로와 캐시 파일은 없다."""
    _copy_component(runner)
    with zipfile.ZipFile(_package(runner)) as archive:
        names = {name for name in archive.namelist() if not name.endswith("/")}
    expected = {
        path.relative_to(COMPONENT).as_posix()
        for path in COMPONENT.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }
    assert {"manifest.json", "__init__.py"} <= names
    assert names == expected


def test_zip_manifest_version_is_the_release_version(runner):
    """Given manifest 버전을 새 버전으로 올렸다
    When 설치용 zip 을 만들면
    Then zip 안의 manifest.json 버전이 릴리스 버전과 같다."""
    _copy_component(runner)
    runner.set_manifest_version("1.3.0")
    assert runner.run("bump", OLD_VERSION="1.3.0", VERSION="1.3.1").returncode == 0
    with zipfile.ZipFile(_package(runner)) as archive:
        assert json.loads(archive.read("manifest.json"))["version"] == "1.3.1"


def test_zip_failure_stops_before_the_release(runner):
    """Given zip 에 담을 파일이 없다
    When 설치용 zip 만들기 단계를 실행하면
    Then 실패하고, 그 뒤의 릴리스 단계는 앞 단계가 실패하면 실행되지 않는다."""
    component = runner.workdir / "custom_components" / "custom_calendar"
    (component / "manifest.json").unlink()
    assert runner.run("package").returncode != 0
    ids = [step.get("id") for step in _job()["steps"]]
    assert ids.index("commit") < ids.index("package") < ids.index("release")
    assert "if" not in _step("release") and "continue-on-error" not in _step("package")


def test_hacs_json_installs_the_attached_zip():
    """Given hacs.json
    When 설치 설정을 읽으면
    Then 워크플로가 첨부하는 zip 을 설치하고, zip 이 없는 기본 브랜치는 고를 수 없게 숨긴다."""
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert _workflow()["env"]["ASSET"] == ASSET
    assert hacs["zip_release"] is True
    assert hacs["filename"] == ASSET
    assert hacs["hide_default_branch"] is True


# ---------- main 옮기기 ----------

def test_main_moves_to_version_commit_without_force(runner):
    """Given 만든 버전 커밋
    When main 옮기기 단계를 실행하면
    Then 덮어쓰지 않고(force=false) main 을 그 커밋으로 빨리 감는다."""
    key = f"PATCH repos/{REPO}/git/refs/heads/main"
    runner.responses[key] = {"object": {"sha": "b" * 40}}
    result = runner.run("move_main", TARGET="b" * 40, TAG="v1.3.1")
    assert result.returncode == 0, result.stderr
    call = next(call for call in runner.calls() if call["key"] == key)
    assert call["fields"] == {"sha": "b" * 40, "force": "false"}


def test_main_move_failure_explains_what_to_do(runner):
    """Given main 이 그 사이 바뀌어 빨리 감기가 안 된다
    When main 옮기기 단계를 실행하면
    Then 실패하고, 버전 PR 을 머지하라고 알려 준다."""
    runner.responses[f"PATCH repos/{REPO}/git/refs/heads/main"] = {"__status__": 1}
    result = runner.run("move_main", TARGET="b" * 40, TAG="v1.3.1")
    assert result.returncode != 0
    assert "1.3.1" in result.stdout


# ---------- 테스트 준비 자체 ----------

def test_steps_work_whatever_the_repository_manifest_version_is(runner):
    """Given 저장소 manifest 버전이 1.3.0 이 아니다(릴리스로 올라간 뒤 등, 여기서는 9.9.9)
    When 테스트가 manifest 버전을 1.3.0 으로 정하고 새 버전 계산과 버전 수정을 실행하면
    Then 저장소 버전과 상관없이 정한 버전에서 계산하고 바꾼다."""
    path = runner.workdir / MANIFEST
    path.write_text(re.sub(r'"version": "[^"]*"', '"version": "9.9.9"', path.read_text(encoding="utf-8")))
    runner.set_manifest_version("1.3.0")
    runner.responses[RELEASES_KEY] = _release_list(("v1.3.0", False, False))
    assert runner.run("version", BUMP="patch").returncode == 0
    assert runner.outputs()["version"] == "1.3.1"
    assert runner.run("bump", OLD_VERSION="1.3.0", VERSION="1.3.1").returncode == 0
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == "1.3.1"
