"""릴리스 워크플로 테스트용 가짜 gh 명령.

FAKE_GH_DIR/responses.json 에서 "메서드 경로" 키로 응답을 찾아 돌려주고,
모든 호출을 FAKE_GH_DIR/calls.jsonl 에 남긴다.
- 응답 값이 {"__status__": 1} 이면 실패(종료 코드 1)한다.
- --jq 가 있으면 jq -r 로 걸러서 출력한다(gh 와 같이 문자열은 따옴표 없이).
- gh release create 는 호출만 남기고, --notes-file 의 내용도 함께 남긴다.
- gh release view 는 가짜 주소를 출력한다.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

# 값을 하나 받는 gh api 옵션
API_OPTIONS_WITH_VALUE = {"-X", "--method", "-f", "-F", "--jq", "-H", "--input"}


def _record(call: dict) -> None:
    with open(Path(os.environ["FAKE_GH_DIR"]) / "calls.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(call, ensure_ascii=False) + "\n")


def _api(args: list[str]) -> int:
    method, endpoint, jq_expr, fields, body = "GET", None, None, {}, None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in API_OPTIONS_WITH_VALUE:
            value = args[i + 1]
            if arg in ("-X", "--method"):
                method = value
            elif arg == "--jq":
                jq_expr = value
            elif arg in ("-f", "-F"):
                key, _, val = value.partition("=")
                fields[key] = val
            elif arg == "--input":
                body = Path(value).read_text(encoding="utf-8")
            i += 2
            continue
        if not arg.startswith("-") and endpoint is None:
            endpoint = arg
        i += 1
    if fields and method == "GET":
        method = "POST"  # gh api 는 -f 가 있으면 POST 로 보낸다
    key = f"{method} {endpoint}"
    _record({"cmd": "api", "key": key, "fields": fields, "body": body})
    responses = json.loads((Path(os.environ["FAKE_GH_DIR"]) / "responses.json").read_text(encoding="utf-8"))
    if key not in responses:
        print(f"fake gh: 응답 없음: {key}", file=sys.stderr)
        return 1
    response = responses[key]
    if isinstance(response, dict) and response.get("__status__"):
        print(f"fake gh: 실패 응답: {key}", file=sys.stderr)
        return response["__status__"]
    text = response if isinstance(response, str) else json.dumps(response)
    if jq_expr is None:
        sys.stdout.write(text)
        return 0
    result = subprocess.run(["jq", "-r", jq_expr], input=text, capture_output=True, text=True)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result.returncode


def _release(args: list[str]) -> int:
    sub = args[0]
    if sub == "view":
        print("https://example.invalid/release")
        return 0
    notes = None
    if "--notes-file" in args:
        notes = Path(args[args.index("--notes-file") + 1]).read_text(encoding="utf-8")
    _record({"cmd": f"release {sub}", "args": args[1:], "notes": notes})
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["api"]:
        return _api(args[1:])
    if args[:1] == ["release"]:
        return _release(args[1:])
    print(f"fake gh: 모르는 명령: {args}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
