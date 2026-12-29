"""Write content with a Claude Pro/Max plan: run the Claude Code CLI (`claude -p`) signed in on this PC.

No API key is involved. The CLI is started so that it can only answer with text: no tools, no MCP servers,
no project files or skills, because prompts contain trend titles that strangers wrote.
For personal use on your own PC. To offer this app to other people, use the API key provider instead.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .llm import LLMError, LLMLimitError

TIMEOUT_SEC = 600
PLAN_LOGINS = {"claude.ai", "oauth_token"}  # `claude auth status` values that mean a Claude plan
SYSTEM = "You write content for short videos. Answer with plain text only, exactly in the format the user asks for."
# Any of these would make the CLI bill an API account (or another provider) instead of using the plan.
BILLING_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_PROFILE",
                "ANTHROPIC_FEDERATION_RULE_ID", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                "CLAUDE_CODE_USE_FOUNDRY")
LOGIN_HELP = "Mở PowerShell, chạy: claude auth login, rồi đăng nhập bằng tài khoản có gói Pro."
_plan: str | None = None  # remembered after the first successful check


def find_cli() -> str:
    custom = os.getenv("CLAUDE_CODE_PATH", "").strip().strip('"')
    if custom:
        if Path(custom).is_file():
            return custom
        raise LLMError(f"Không thấy file CLAUDE_CODE_PATH: {custom}")
    found = shutil.which("claude.exe") or shutil.which("claude")
    if found and found.lower().endswith((".cmd", ".bat")):  # npm install: call the real program behind the wrapper
        exe = Path(found).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        found = str(exe) if exe.is_file() else found
    if found:
        return found
    for name in ("claude.exe", "claude"):  # default install folder, when it is not on PATH yet
        p = Path.home() / ".local" / "bin" / name
        if p.is_file():
            return str(p)
    raise LLMError("Chưa cài Claude Code. Mở PowerShell, chạy: irm https://claude.ai/install.ps1 | iex "
                   "rồi claude auth login, sau đó khởi động lại worker và backend.")


def _run(args: list[str], text: str = "", timeout: int = TIMEOUT_SEC) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k.upper() not in BILLING_VARS}
    try:
        return subprocess.run([find_cli(), *args], input=text, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env, cwd=tempfile.gettempdir(),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise LLMError(f"Claude Code không trả lời sau {timeout} giây") from None
    except OSError as e:
        raise LLMError(f"Không chạy được Claude Code: {e}") from None


def check_plan(refresh: bool = False) -> str:
    """Name of the signed-in plan ("pro", "max"...). Refuses sign-ins that are billed as API usage."""
    global _plan
    if _plan is None or refresh:
        _plan = None
        r = _run(["auth", "status"], timeout=60)
        try:
            st = json.loads(r.stdout)
        except ValueError:
            raise LLMError("Không đọc được trạng thái đăng nhập của Claude Code. Chạy: claude update, rồi thử lại. "
                           f"{(r.stderr or r.stdout)[:200]}") from None
        if not st.get("loggedIn"):
            raise LLMError(f"Claude Code chưa đăng nhập. {LOGIN_HELP}")
        if st.get("authMethod") not in PLAN_LOGINS or st.get("apiProvider", "firstParty") != "firstParty":
            raise LLMError(f"Claude Code đang đăng nhập kiểu trả tiền theo API, không phải gói Pro. {LOGIN_HELP}")
        _plan = st.get("subscriptionType") or "Claude"
    return _plan


def complete(text: str, model: str) -> str:
    global _plan
    check_plan()
    r = _run(["-p", "--output-format", "json", "--model", model, "--tools", "", "--strict-mcp-config",
              "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
              "--system-prompt", SYSTEM], text)
    try:
        out = json.loads(r.stdout)
        answer = str(out.get("result") or "")
    except (ValueError, AttributeError):
        raise LLMError(f"Claude Code lỗi (mã {r.returncode}): {(r.stderr or r.stdout).strip()[:300]}") from None
    if not out.get("is_error"):
        return answer
    kind = out.get("api_error")
    if kind == "usage_limit_reached" or "hit your" in answer:
        raise LLMLimitError(f"Gói Claude đã hết hạn mức: {answer[:200]}")
    if kind == "no_credential" or "/login" in answer or out.get("api_error_status") == 401:
        _plan = None
        raise LLMError(f"Claude Code cần đăng nhập lại. {LOGIN_HELP}")
    raise LLMError(f"Claude Code ({model}) lỗi: {answer[:300] or out.get('subtype')}")
