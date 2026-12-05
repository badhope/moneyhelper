"""LiteLLM 调用层：流式叙述、短文本、JSON 补全与一次性 chat。

四项能力共用一个 `_kwargs()` 组装器与一份备选链，避免每个函数各自拼一遍
temperature/timeout/api_base —— 历史上这类重复导致"改超时只改了两处、
第三处还是 30s"，排查成本远高于省下的几行。
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import litellm

from . import llm as _facade
from .llm_budget import allow
from .logging_utils import get_logger

_log = get_logger("llm")


def _kwargs(
    cfg: dict[str, Any],
    messages: list[dict[str, str]],
    *,
    temperature: float,
    max_tokens: int,
    timeout: float,
    stream: bool = False,
) -> dict[str, Any]:
    """统一的 acompletion 参数：端点/密钥/重试/超时只在这里定一次。"""
    kw: dict[str, Any] = {
        "model": cfg["litellm_model"],
        "messages": messages,
        "temperature": temperature,
        "stream": stream,
        "max_tokens": max_tokens,
        "timeout": timeout,
        "num_retries": 2,  # 429/5xx 由 LiteLLM 指数退避
        "api_base": cfg.get("base") or None,
    }
    if cfg.get("key"):
        kw["api_key"] = cfg["key"]
    if cfg.get("provider") == "doubao":
        kw["stream_timeout"] = 60  # 豆包首包慢，单独放宽流式超时
    return kw


def _models(cfg: dict[str, Any]) -> list[str]:
    """主模型 + 备选链：优先设置里配的，其次内置廉价档。"""
    primary = cfg["litellm_model"]
    configured = [
        m.strip() for m in str(cfg.get("fallback") or "").split(",") if m.strip()
    ]
    builtin: list[str] = []
    name = str(cfg.get("model", "")).lower()
    if "gpt-4" in name and "mini" not in name:
        builtin.append("openai/gpt-4o-mini")
    elif "claude" in name and "haiku" not in name:
        builtin.append("anthropic/claude-3-5-haiku-latest")
    # 同一模型不去重会白发一次请求
    return [primary] + [m for m in configured + builtin if m != primary]


async def stream_narrate(
    system: str, user: str, fallback: str, usage_out: dict[str, int] | None = None
) -> AsyncIterator[tuple[str, str]]:
    """流式调用；失败或空流时整体退回模板。产出 (文本增量, 来源)。"""
    cfg = await _facade._config()
    if cfg is None or not await allow():
        yield fallback, "template"
        return

    got_any = False
    last_err: Exception | None = None
    for model in _models(cfg):
        try:
            kwargs = _kwargs(
                cfg,
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.2,
                max_tokens=2048,
                timeout=30,
                stream=True,
            )
            kwargs["model"] = model
            response = await litellm.acompletion(**kwargs)

            async for chunk in response:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                # DeepSeek thinking 流：思考走 reasoning_content，正文走 content。
                # 单列来源，避免推理草稿混进答案。
                reasoning = getattr(delta, "reasoning_content", None)
                if reasoning:
                    got_any = True
                    yield reasoning, "reasoning"
                text = getattr(delta, "content", None)
                if text:
                    got_any = True
                    yield text, "llm"

            _record_usage(response, model, usage_out)
            return  # 成功了，不继续 fallback

        except Exception as e:  # noqa: BLE001 — 任何失败都走下一档
            last_err = e
            _log.warning("litellm stream_narrate failed (%s): %s", model, e)
            if got_any:
                break  # 已经吐过字，再切模型会出现两套口径

    if not got_any:
        if last_err:
            _log.warning("stream_narrate all models failed: %s", last_err)
        yield fallback, "template"


def _record_usage(response: Any, model: str, usage_out: dict[str, int] | None) -> None:
    """回传 token 用量并记一条成本日志（预算闸与审计的数据来源）。"""
    try:
        usage = getattr(response, "usage", None)
        if usage is not None and usage_out is not None:
            usage_out["prompt"] = int(getattr(usage, "prompt_tokens", 0) or 0)
            usage_out["completion"] = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = getattr(response, "_hidden_params", {}).get("response_cost")
        if cost is not None:
            prompt_tk = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
            compl_tk = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
            _log.info("litellm %s: prompt=%d compl=%d cost=$%.4f",
                      model, prompt_tk, compl_tk, cost)
    except Exception:  # noqa: BLE001 — 计量失败不影响答案
        pass


async def stream_text_short(user: str, timeout: float = 20.0) -> str | None:
    """非流式单次完成，返回纯文本。用于长会话摘要等场景。"""
    cfg = await _facade._config()
    if cfg is None or not await allow():
        return None
    try:
        response = await litellm.acompletion(
            **_kwargs(
                cfg,
                [
                    {"role": "system", "content": "你是长会话压缩器，只输出一段简洁的中文摘要。"},
                    {"role": "user", "content": user},
                ],
                temperature=0.2,
                max_tokens=512,
                timeout=timeout,
            )
        )
        return (response.choices[0].message.content or "").strip() or None
    except Exception as e:  # noqa: BLE001
        _log.warning("stream_text_short failed: %s", e)
        return None


async def json_complete(system: str, user: str, timeout: float = 20.0) -> dict | None:
    """非流式单次完成，期望返回 JSON 对象（结构化解析）。"""
    cfg = await _facade._config()
    if cfg is None or not await allow():
        return None
    try:
        response = await litellm.acompletion(
            **_kwargs(
                cfg,
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.1,
                max_tokens=1024,
                timeout=timeout,
            )
        )
        content = response.choices[0].message.content or ""
    except Exception as e:  # noqa: BLE001
        _log.warning("json_complete failed: %s", e)
        return None

    m = re.search(r"\{[\s\S]*\}", content)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


async def litellm_chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.3,
    timeout: float = 60.0,
) -> str | None:
    """走 LiteLLM 的 chat completion。失败返回 None，由调用方降级。"""
    cfg = await _facade._config()
    if not cfg or not await allow():
        return None
    try:
        kw = _kwargs(cfg, messages, temperature=temperature, max_tokens=1024, timeout=timeout)
        if model:
            provider = _facade._detect_provider(model, str(cfg.get("base") or ""))
            kw["model"] = _facade._to_litellm_model(model, provider, str(cfg.get("base") or ""))
        resp = await litellm.acompletion(**kw)
        return resp.choices[0].message.content
    except Exception as e:  # noqa: BLE001 — 降级路径
        _log.warning("litellm.chat_failed: %s", e)
        return None
