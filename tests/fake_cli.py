"""Scripted local provider. Each call claims a unique numbered file."""
import json
import os
from pathlib import Path
import sys
import time

scenario = Path(os.environ["FAKE_SCENARIO"])
data = json.loads(scenario.read_text("utf8"))
args = sys.argv[1:]
if args == ["usage"]:
    print(data.get("usage", "Gemini Models\tWeekly Limit Remaining\t90%\t2036-01-01T00:00:00Z"))
    sys.exit()
if args[0] in ("--version", "login", "auth"):
    print("fake")
    sys.exit()
provider = {"exec": "astra", "--mode": "neon", "-p": "claude"}[args[0]]
if provider == "claude":
    assert not list(Path.cwd().iterdir())
prompt = args[-1].split("=", 1)[1] if provider == "neon" else sys.stdin.read()
if prompt == "Read .ork-brief.md and do it":
    prompt = Path(".ork-brief.md").read_text("utf8")
assert not os.getenv("OPENAI_API_KEY") and not os.getenv("CLAUDE_CODE_ENTRYPOINT")
for i in range(100):
    record = scenario.parent / f"{provider}-{i}.json"
    try:
        record.touch(exist_ok=False)
        break
    except FileExistsError:
        pass
steps = data.get(provider, [])
step = steps[i] if i < len(steps) else {"error": "unscripted call"}
step = data.get(Path.cwd().name, step)
start = time.time()
skills = sorted(p.parent.name for p in Path(".ork-skills").glob("*/SKILL.md") if p.is_file())
if os.path.lexists(".env"):
    (scenario.parent / "leaked").touch()
time.sleep(step.get("sleep", 0))
for folder, key in ((Path.cwd(), "write"), (scenario.parent/"project", "user")):
    for name, content in step.get(key, {}).items():
        p = folder / name
        p.parent.mkdir(exist_ok=True, parents=True)
        if content is None:
            p.unlink(missing_ok=True)
        else:
            p.write_text(content, encoding="utf8")
text, error = step.get("text", "Bitti"), step.get("error")
if not isinstance(text, str):
    text = json.dumps(text)
record.write_text(json.dumps(dict(start=start, end=time.time(), prompt=prompt, args=args, skills=skills,
                                  cwd=Path.cwd().name)), encoding="utf8")
usage = dict(input_tokens=11, output_tokens=5) | step.get("usage", {})
print(step.get("stderr", ""), file=sys.stderr)
if provider == "astra":
    print(json.dumps(dict(type="item.completed", item=dict(type="error", message="quota warning"))))
    print(json.dumps(dict(type="item.completed", item=dict(type="agent_message", text=text))))
    print(json.dumps(dict(type="turn.completed", usage={**usage, "cached_input_tokens": 2})))
    if error:
        print(json.dumps(dict(type="turn.failed", error=error)))
elif provider == "neon":
    print(json.dumps(dict(status="ERROR" if error else "SUCCESS", response=text, error=error, usage=usage)))
else:
    print(json.dumps(dict(result=error or text, is_error=bool(error), usage=usage)))
sys.exit(step.get("exit", 0))
