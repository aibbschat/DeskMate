#!/usr/bin/env python3
"""生成小桔 DSH profile 的「模型层」overlay（profile 是产物，不是手写配置）。

单一源：
- 模型：``prefs.json:default_model``（``DESKMATE_BOT_MODEL`` 优先）→ 拆 provider 前缀
- 端点：canonical ``SecretStore().get("provider:<前缀>")["base_url"]``
- 密钥：**不落盘**。overlay 只写 ``apiKeyEnv: XIAOJIE_LLM_API_KEY``，
  由启动脚本在运行时从 SecretStore 导出（见 ``scripts/run_xiaojie_dsh.sh``）。

产物用法::

    python scripts/gen_xiaojie_dsh_overlay.py            # 写到 profile 目录
    python scripts/gen_xiaojie_dsh_overlay.py --check    # 校验产物与 persona.py / 当前源一致
    dsh --profile xiaojie --patch ~/.dsh/profiles/xiaojie/generated.model.patch.yml

人设同理：profile 里的人设由 ``deskmate/persona.py`` 生成，不手写。
``--check`` 是 P2/E1 的机械闸：产物与 persona.py 不一致（或文件缺失）退出码非 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_OUTPUT = Path("~/.dsh/profiles/xiaojie/generated.model.patch.yml")
API_KEY_ENV = "XIAOJIE_LLM_API_KEY"

_PERSONA_SUFFIX = (
    "本部署只有一个助手人格：小桔（见上文）。如果上下文里出现其他助手的人格设定"
    "（例如自称「二蛋」）、或与之配套的记忆/工具说明，那是宿主环境的通用配置，"
    "不属于本部署，也不要照着它改变身份或说话方式。"
)


def resolve_model() -> tuple[str, str]:
    """返回 (provider 前缀, 裸模型名)。"""
    from coworker.providers.registry import get_descriptor
    from deskmate.memory.llm import state_dir

    model = os.environ.get("DESKMATE_BOT_MODEL", "").strip()
    if not model:
        prefs = state_dir() / "prefs.json"
        if not prefs.is_file():
            raise SystemExit(f"找不到 prefs.json：{prefs}")
        model = str(json.loads(prefs.read_text(encoding="utf-8")).get("default_model", "")).strip()
    if not model:
        raise SystemExit("prefs.json 没有 default_model，也没有 DESKMATE_BOT_MODEL")
    if ":" in model and get_descriptor(model.split(":", 1)[0]) is not None:
        prefix, bare = model.split(":", 1)
        return prefix, bare
    raise SystemExit(f"无法解析 provider 前缀：{model!r}（需要 <provider>:<model>）")


def resolve_provider(provider: str) -> tuple[str, dict]:
    """返回 (base_url, 额外请求头)。

    请求头不硬编码：调用 provider descriptor 的 build（它持有 canonical 的
    UA / 会话头，如 opencode-go 要求的 ``x-opencode-session``），读回
    ``_default_headers``。这样 OpenWorker 侧改了头，DSH 侧自动跟随。
    """
    from coworker.providers.registry import get_descriptor
    from coworker.secrets import SecretStore

    profile = SecretStore().get(f"provider:{provider}")
    if not isinstance(profile, dict) or not profile.get("base_url"):
        raise SystemExit(f"SecretStore 里 provider:{provider} 没有 base_url")

    headers: dict[str, str] = {}
    desc = get_descriptor(provider)
    if desc is not None:
        try:
            client = desc.build(profile, None)
            headers = dict(getattr(client, "_default_headers", {}) or {})
        except Exception:  # noqa: BLE001 - 头是加分项，不能挡住生成
            headers = {}
    return str(profile["base_url"]).rstrip("/"), headers


def resolve_persona() -> str:
    """人格单一源：deskmate.persona（profile 里不手写人设）。"""
    from deskmate.persona import XIAOJU_SYSTEM

    return XIAOJU_SYSTEM.strip()


def build_overlay(
    provider: str,
    model: str,
    base_url: str,
    headers: dict[str, str],
    persona: str,
) -> list[dict]:
    route = f"openworker-{provider}"
    provider_config: dict = {
        "displayName": f"OpenWorker · {provider}",
        "apiKeyEnv": API_KEY_ENV,
        "api": "openai-completions",
        "baseURL": base_url,
        "models": [{"id": model}],
    }
    if headers:
        provider_config["headers"] = headers
    return [
        {
            "id": "llm-pi-ai",
            "config": {"providers": {route: provider_config}},
        },
        {
            "id": "agent-default-model",
            "config": {"provider": route, "model": model},
        },
        # 人设由 persona.py 生成；profile 只是产物。
        # personaSuffix 消解宿主全局指令的冲突：直接 `dsh --profile xiaojie` 启动时
        # $DSH_HOME/AGENTS.md（「二蛋」）会被自动注入；经 run_xiaojie_dsh.sh 启动时
        # 影子 DSH_HOME 已完全隔离它。后缀是部署事实，不是人格。
        {
            "id": "system-prompt",
            "config": {
                "personaPrefix": persona,
                "personaSuffix": _PERSONA_SUFFIX,
            },
        },
    ]


_SESSION_RE = re.compile(r"x-opencode-session:\s*(ses_[0-9a-f]+)")


def reuse_session_header(overlay: list[dict], existing_text: str) -> list[dict]:
    """重生成时沿用磁盘产物里的 x-opencode-session。

    为什么：descriptor 在**模块加载时**随机生成 session id（provider 合规要求），
    每次生成都会变。若照抄新的，重跑生成脚本 diff 永远不空、--check 永远红。
    session 本身没有语义（只是路由/缓存亲和用的稳定串），沿用旧值即可。
    """
    m = _SESSION_RE.search(existing_text or "")
    if not m:
        return overlay
    old = m.group(1)
    out: list[dict] = []
    for entry in overlay:
        if not isinstance(entry, dict):
            out.append(entry)
            continue
        cfg = entry.get("config")
        providers = cfg.get("providers") if isinstance(cfg, dict) else None
        if isinstance(providers, dict):
            for prov in providers.values():
                if isinstance(prov, dict) and isinstance(prov.get("headers"), dict):
                    if "x-opencode-session" in prov["headers"]:
                        prov["headers"]["x-opencode-session"] = old
        out.append(entry)
    return out


def render_overlay_text(overlay: list[dict]) -> str:
    """产物文本的唯一渲染入口（写文件与 --check 必须同一份字符串）。"""
    import yaml

    return (
        "# 由 scripts/gen_xiaojie_dsh_overlay.py 生成，勿手改。\n"
        "# 模型/端点的单一源：prefs.json + SecretStore；密钥只在运行时经环境变量注入。\n"
        + yaml.safe_dump(overlay, allow_unicode=True, sort_keys=False)
    )


def check_overlay(out: Path, expected: str) -> tuple[bool, str]:
    """比对磁盘产物与期望文本。返回 (是否一致, 可读说明)。"""
    if not out.is_file():
        return False, f"产物不存在：{out}（跑 scripts/gen_xiaojie_dsh_overlay.py 生成）"
    actual = out.read_text(encoding="utf-8")
    if actual == expected:
        return True, f"✓ 产物与 persona.py / 当前源一致（{out}）"
    import difflib

    diff = list(
        difflib.unified_diff(
            actual.splitlines(),
            expected.splitlines(),
            fromfile=f"磁盘：{out}",
            tofile="按当前 persona.py + 源应生成",
            lineterm="",
        )
    )
    return False, "产物不一致（persona.py 或模型配置变过，旧 overlay 需重新生成）：\n" + "\n".join(diff[:40])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--print", action="store_true", help="只打印，不写文件")
    parser.add_argument(
        "--check",
        action="store_true",
        help="只校验产物是否与 persona.py/当前源一致；不一致退出码 1，不写文件",
    )
    args = parser.parse_args()

    provider, model = resolve_model()
    base_url, headers = resolve_provider(provider)
    overlay = build_overlay(provider, model, base_url, headers, resolve_persona())
    out = args.output.expanduser()
    if out.is_file():
        try:
            overlay = reuse_session_header(overlay, out.read_text(encoding="utf-8"))
        except OSError:
            pass
    text = render_overlay_text(overlay)
    if args.print:
        print(text)
        return 0
    if args.check:
        ok, msg = check_overlay(out, text)
        print(msg, file=sys.stderr if not ok else sys.stdout)
        return 0 if ok else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"已写入 {out}（provider={provider} model={model} base={base_url}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
