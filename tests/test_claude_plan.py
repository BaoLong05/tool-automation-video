"""Writing with a Claude plan through the Claude Code CLI (a stand-in program plays the CLI here)."""
import json
import sys
from datetime import timedelta

import pytest
from sqlmodel import select

from backend.app import worker
from backend.app.models import Job, Notification, Video, utcnow
from backend.app.services import claude_code, llm
from backend.app.services import settings as cfg
from backend.app.services.actions import enqueue
from backend.app.services.diagnostics import test_group as check_group

OK = {"is_error": False, "result": '{"ok": "xin chào"}'}
LIMIT = {"is_error": True, "api_error": "usage_limit_reached", "api_error_status": 429,
         "result": "You've hit your 5-hour limit · resets 9:34am"}


@pytest.fixture()
def cli(tmp_path, monkeypatch):
    """Records what the program receives and answers with cli.auth / cli.reply."""
    script = tmp_path / "fake.py"
    script.write_text(
        "import json,os,sys,pathlib\n"
        "d=pathlib.Path(__file__).parent\n"
        "auth='auth' in sys.argv\n"
        "if not auth: (d/'seen.json').write_text(json.dumps({'args':sys.argv[1:],'cwd':os.getcwd(),"
        "'in':sys.stdin.buffer.read().decode('utf-8'),'env':dict(os.environ)}),encoding='utf-8')\n"
        "sys.stdout.buffer.write((d/('auth.json' if auth else 'reply.json')).read_bytes())\n", encoding="utf-8")

    class Cli:
        def auth(self, **kw):
            (tmp_path / "auth.json").write_text(json.dumps(
                {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty",
                 "subscriptionType": "pro", **kw}), encoding="utf-8")

        def reply(self, d):
            (tmp_path / "reply.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

        def seen(self):
            return json.loads((tmp_path / "seen.json").read_text(encoding="utf-8"))
    c = Cli()
    c.auth(), c.reply(OK)
    monkeypatch.setattr(claude_code, "_plan", None)
    real = claude_code.subprocess.run
    monkeypatch.setattr(claude_code, "find_cli", lambda: "claude")
    monkeypatch.setattr(claude_code.subprocess, "run",
                        lambda a, **k: real([sys.executable, str(script), *a[1:]], **k))
    return c


def test_plan_is_used_and_never_an_api_key(session, cli, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-must-not-leak")
    monkeypatch.setenv("LLM_API_TOKEN", "")
    msg = check_group(session, "content")
    assert "gói pro" in msg
    seen = cli.seen()
    assert "xin chào" in seen["in"] and "ANTHROPIC_API_KEY" not in seen["env"]
    a = seen["args"]
    assert a[a.index("--tools") + 1] == "" and a[a.index("--model") + 1] == "claude-sonnet-5-6"


def test_other_sign_ins_are_refused(cli):
    cli.auth(authMethod="api_key")
    with pytest.raises(llm.LLMError, match="không phải gói Pro"):
        claude_code.complete("x", "claude-sonnet-5-6")
    cli.auth(loggedIn=False, authMethod="none")
    with pytest.raises(llm.LLMError, match="chưa đăng nhập"):
        claude_code.complete("x", "claude-sonnet-5-6")


def test_limit_waits_then_finishes(session, cli, monkeypatch):
    monkeypatch.setenv("LLM_API_TOKEN", "")
    cli.reply(LIMIT)
    vids = [Video(channel_id=1, trend_source="manual", trend_item_id=str(i), trend_title="Mèo") for i in (1, 2)]
    for v in vids:
        session.add(v)
        session.flush()
        enqueue(session, v, "script", source="auto")
    session.commit()
    ids = [worker.claim_next_job("light") for _ in vids]
    for i in ids:
        worker.run_job(i)
    session.expire_all()
    jobs = session.exec(select(Job)).all()
    assert [j.status for j in jobs] == ["queued", "queued"] and "hạn mức" in jobs[0].error
    assert all(session.get(Video, v.id).status != "failed" for v in vids)
    assert worker.claim_next_job("light") is None  # not before run_after
    assert len(session.exec(select(Notification)).all()) == 1

    scenes = [{"n": i, "narration": " ".join(["mèo"] * 20), "visual_prompt": "cat"} for i in range(1, 6)]
    cli.reply({"is_error": False, "result": json.dumps(
        {"title": "T", "caption": "c", "hashtags": ["#a"], "hook": "h", "scenes": scenes, "cta": "x"})})
    jobs[0].run_after = utcnow() - timedelta(seconds=1)
    session.add(jobs[0])
    session.commit()
    worker.run_job(worker.claim_next_job("light"))
    session.expire_all()
    assert jobs[0].status == "done" and jobs[0].error is None

    jobs[1].payload = {**jobs[1].payload, "limit_since": (utcnow() - timedelta(days=2)).timestamp()}
    session.add(jobs[1])
    session.commit()
    cli.reply(LIMIT)
    worker.run_job(jobs[1].id)
    session.expire_all()
    assert jobs[1].status == "failed"  # gives up after a day


def test_env_can_select_the_plan(session, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "claude_code/claude-haiku-5-5")
    monkeypatch.setenv("LLM_API_TOKEN", "")
    assert cfg.content_model(session)[0] == "claude_code/claude-haiku-5-5"
