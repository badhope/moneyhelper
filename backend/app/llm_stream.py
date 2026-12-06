"""LiteLLM 调用层：流式叙述、短文本、JSON 补全与一次性 chat。

四项能力共用一个 `_kwargs()` 组装器、一份备选链、一个 `_one_shot()` 执行器：
参数、超时、重试、追踪只在各一处定义，避免"改超时只改了两处"的重复事故。

追踪（llm_calls 表）只记事实：模型/延迟/token/成本/是否走备选/成败。
不记 prompt 正文——财务问答的 prompt 里有资产负债明细，落库等于把数据边界又撕开。
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import litellm

from . import ctx_budget
from . import llm as _facade
from .llm_budget import allow
from .logging_utils import get_logger

_log = get_logger("llm")

# 支持 json_schema 严格模式的供应商；其余（含聚合端点/本地推理）先退到 json_object，
# 失败再退无 response_format —— 兼容性优先，约束是加分项而不是前提。
_SCHEMA_PROVIDERS = {"qwen", "doubao", "anthropic", "gemini"}


def _kwargs(
    cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    *,
    temperature: float,
    max_tokens: int | None,
    timeout: float,
    stream: bool = False,
    retries: int = 2,
    reserve: int = 0,
    trim_out: dict[str, int] | None = None,
) -> dict[str, Any]:
    """统一的 acompletion 参数：端点/密钥/重试/超时只在这里定一次。

    四条调用路径（narrate/summary/json/tool）都从这里出发，改超时或重试次数
    只需要改这一处。messages 在这里过一次上下文预算（超窗先压，不等端点报错）。
    """
    messages, _trim = ctx_budget.fit(
        messages, model=cfg["litellm_model"], max_tokens=max_tokens, reserve=reserve
    )
    if trim_out is not None and _trim:
        trim_out.update(_trim)  # 交给调用方落进追踪：这轮是裁剪过的
    messages = cache_mark(messages, cfg["litellm_model"])
    kw: dict[str, Any] = {
        "model": cfg["litellm_model"],
        "messages": messages,
        "temperature": temperature,
        "stream": stream,
        "timeout": timeout,
        "num_retries": retries,  # 429/5xx 由 LiteLLM 指数退避
        "api_base": cfg.get("base") or None,
    }
    if max_tokens:
        kw["max_tokens"] = max_tokens
    if cfg.get("key"):
        kw["api_key"] = cfg["key"]
    if cfg.get("provider") == "doubao":
        kw["stream_timeout"] = 60  # 豆包首包慢，单独放宽流式超时
    if stream:
        # 流式默认不返回 usage：不显式要，流式那几笔在追踪里就永远是 0 token
        kw["stream_options"] = {"include_usage": True}
    extra = _extra_body()
    if extra:
        kw["extra_body"] = extra  # 本地端点 No-Think 等开关对所有路径一致生效
    return kw


def cache_mark(messages: list[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    """给 Anthropic 系模型的稳定前缀打缓存断点（system 是最大的稳定块）。

    工具循环每轮重发同一份 system+tools，命中缓存的部分按 ~1/10 计价。
    OpenAI 系端点自动前缀缓存、无需标记；其他端点不认 cache_control，原样返回。
    只动最后一条 system：断点之前的内容（tools/system）整体进缓存。
    """
    name = (model or "").lower()
    if "claude" not in name and not name.startswith("anthropic/"):
        return messages
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("role") != "system":
            continue
        content = m.get("content")
        if isinstance(content, str) and content:
            out = list(messages)
            out[i] = {
                **m,
                "content": [
                    {"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}
                ],
            }
            return out
        break  # 已是块形态或空内容：不重复标记
    return messages


def _cached_of(u: Any) -> int:
    """缓存命中的 prompt token：OpenAI 形态在 prompt_tokens_details，
    Anthropic 原生字段是 cache_read_input_tokens（LiteLLM 两种都可能回传）。"""
    if u is None:
        return 0
    det = getattr(u, "prompt_tokens_details", None)
    n = det.get("cached_tokens", 0) if isinstance(det, dict) else getattr(det, "cached_tokens", 0)
    return int(n or getattr(u, "cache_read_input_tokens", 0) or 0)


def _extra_body() -> dict[str, Any] | None:
    """解析 LLM_EXTRA_BODY（JSON 对象）；非法时只告警、不影响主流程。

    本地/国产端点的采样与模板开关差异很大：MiniCPM5 默认 Think 会把 token 全花在
    推理里、一个工具都不调，需要 {"chat_template_kwargs":{"enable_thinking":false}}。
    放环境变量而不是写死，因为 vLLM/SGLang/llama.cpp 支持的字段各家不同。
    """
    raw = os.getenv("LLM_EXTRA_BODY", "").strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        _log.warning("LLM_EXTRA_BODY 不是合法 JSON，已忽略")
        return None
    return parsed if isinstance(parsed, dict) and parsed else None


def _models(cfg: dict[str, Any]) -> list[str]:
    """主模型 + 备选链：优先设置里配的，其次内置廉价档。"""
    primary = cfg["litellm_model"]
    configured = [m.strip() for m in str(cfg.get("fallback") or "").split(",") if m.strip()]
    name = str(cfg.get("model", "")).lower()
    builtin: list[str] = []
    if "gpt-4" in name and "mini" not in name:
        builtin.append("openai/gpt-4o-mini")
    elif "claude" in name and "haiku" not in name:
        builtin.append("anthropic/claude-3-5-haiku-latest")
    return [primary] + [m for m in configured + builtin if m != primary]


def _usage_of(cfg: dict[str, Any] | None, resp: Any, usage: Any = None) -> tuple[int, int, float]:
    """从响应（或流式最后一枚 usage 块）取 token 与成本。

    流式不给 usage 时成本为 0，这里用 LiteLLM 本地价目表按 token 折算，
    免得"流式回答"在成本面板上永远是免费。
    """
    u = usage if usage is not None else (getattr(resp, "usage", None) if resp is not None else None)
    prompt = int(getattr(u, "prompt_tokens", 0) or 0)
    completion = int(getattr(u, "completion_tokens", 0) or 0)
    cost = float((getattr(resp, "_hidden_params", {}) or {}).get("response_cost") or 0)
    if not cost and (prompt or completion) and cfg and cfg.get("litellm_model"):
        try:
            p_cost, c_cost = litellm.cost_per_token(
                model=cfg["litellm_model"], prompt_tokens=prompt, completion_tokens=completion
            )
            cost = float(p_cost or 0) + float(c_cost or 0)
        except Exception:  # noqa: BLE001 — 价目表缺这款模型就按 0 记，不影响调用
            cost = 0.0
    return prompt, completion, cost


async def _trace(
    kind: str,
    cfg: dict[str, Any] | None,
    resp: Any,
    started: float,
    *,
    status: str = "ok",
    error: str = "",
    fallbacks: int = 0,
    usage: Any = None,
    trim: dict[str, int] | None = None,
) -> None:
    """记一条调用事实（best-effort，绝不影响问答）。"""
    try:
        from .db.llm_trace import record_llm_call
        from .run_trace import current as current_trace

        prompt, completion, cost = _usage_of(cfg, resp, usage)
        u = usage if usage is not None else (getattr(resp, "usage", None) if resp is not None else None)
        cached = _cached_of(u)
        latency = int((time.monotonic() - started) * 1000)
        if cost:
            _log.info(
                "litellm %s: prompt=%d compl=%d cost=$%.4f latency=%dms",
                (cfg or {}).get("litellm_model", "?"), prompt, completion, cost, latency,
            )
        await record_llm_call(
            kind=kind,
            model=str((cfg or {}).get("model") or ""),
            provider=str((cfg or {}).get("provider") or ""),
            prompt_tokens=prompt,
            completion_tokens=completion,
            cost=cost,
            latency_ms=latency,
            fallback_count=fallbacks,
            status=status,
            error=error,
            trace_id=current_trace(),
            trim_clipped=int((trim or {}).get("clipped", 0)),
            trim_dropped=int((trim or {}).get("dropped", 0)),
            cached_tokens=cached,
        )
    except Exception:  # noqa: BLE001 — 追踪失败不影响主流程
        pass


async def _one_shot(
    kind: str,
    cfg: dict[str, Any],
    messages: list[dict[str, str]],
    *,
    temperature: float,
    max_tokens: int,
    timeout: float,
    response_format: dict[str, Any] | None = None,
) -> Any:
    """非流式一次调用：统一追踪成功/失败，异常抛给调用方决定降级。"""
    started = time.monotonic()
    trim: dict[str, int] = {}
    try:
        kw = _kwargs(
            cfg,
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            trim_out=trim,
        )
        if response_format:
            kw["response_format"] = response_format
        resp = await litellm.acompletion(**kw)
    except Exception as e:  # noqa: BLE001 — 交调用方降级；此处只记失败
        await _trace(kind, cfg, None, started, status="failed", error=str(e), trim=trim)
        raise
    await _trace(kind, cfg, resp, started, trim=trim)
    return resp


def _response_format(cfg: dict[str, Any], schema: dict[str, Any] | None) -> dict[str, Any]:
    """结构化输出：能严格就严格，不能就 json_object（调用方还有正则兜底）。"""
    base = str(cfg.get("base") or "").lower()
    strict_ok = cfg.get("provider") in _SCHEMA_PROVIDERS or "api.openai.com" in base
    if schema and strict_ok:
        return {
            "type": "json_schema",
            "json_schema": {"name": "result", "schema": schema, "strict": True},
        }
    return {"type": "json_object"}


async def stream_narrate(
    system: str, user: str, fallback: str, usage_out: dict[str, int] | None = None
) -> AsyncIterator[tuple[str, str]]:
    """流式调用；失败或空流时整体退回模板。产出 (文本增量, 来源)。"""
    cfg = await _facade._config()
    if cfg is None or not await allow():
        yield fallback, "template"
        return

    started = time.monotonic()
    got_any = False
    last_err: Exception | None = None
    attempts = 0
    trim: dict[str, int] = {}
    for model in _models(cfg):
        attempts += 1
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
                trim_out=trim,
            )
            kwargs["model"] = model
            try:
                response = await litellm.acompletion(**kwargs)
            except Exception:
                # 有的端点不认 stream_options（include_usage）：同一模型退一次再发，
                # 不能让"要不要用量"把整条回答打成模板。
                if "stream_options" not in kwargs:
                    raise
                kwargs.pop("stream_options")
                _log.warning("stream_options rejected, retry without usage (model=%s)", model)
                response = await litellm.acompletion(**kwargs)

            last_usage: Any = None
            async for chunk in response:
                if getattr(chunk, "usage", None) is not None:
                    last_usage = chunk.usage  # include_usage 的最后一枚（choices 为空）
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

            prompt, completion, _ = _usage_of(cfg, response, last_usage)
            if usage_out is not None:
                usage_out["prompt"] = prompt
                usage_out["completion"] = completion
            await _trace(
                "narrate", cfg, response, started,
                fallbacks=attempts - 1, usage=last_usage, trim=trim,
            )
            return  # 成功了，不继续 fallback

        except Exception as e:  # noqa: BLE001 — 任何失败都走下一档
            last_err = e
            _log.warning("litellm stream_narrate failed (%s): %s", model, e)
            if got_any:
                break  # 已经吐过字，再切模型会出现两套口径

    if not got_any:
        if last_err:
            _log.warning("stream_narrate all models failed: %s", last_err)
        await _trace(
            "narrate", cfg, None, started,
            status="failed", error=str(last_err or "empty stream"), fallbacks=attempts,
            trim=trim,
        )
        yield fallback, "template"


async def stream_text_short(user: str, timeout: float = 20.0) -> str | None:
    """非流式单次完成，返回纯文本。用于长会话摘要等场景。"""
    cfg = await _facade._config()
    if cfg is None or not await allow():
        return None
    try:
        resp = await _one_shot(
            "summary",
            cfg,
            [
                {"role": "system", "content": "你是长会话压缩器，只输出一段简洁的中文摘要。"},
                {"role": "user", "content": user},
            ],
            temperature=0.2,
            max_tokens=512,
            timeout=timeout,
        )
        return (resp.choices[0].message.content or "").strip() or None
    except Exception as e:  # noqa: BLE001
        _log.warning("stream_text_short failed: %s", e)
        return None


async def json_complete(
    system: str,
    user: str,
    timeout: float = 20.0,
    schema: dict[str, Any] | None = None,
) -> dict | None:
    """非流式单次完成，期望返回 JSON 对象（结构化解析）。

    schema 只做"尽量约束"：端点不支持严格模式退 json_object，再失败退无
    response_format，最后仍用正则抠 JSON —— 多一道约束，不多一条死路。
    """
    cfg = await _facade._config()
    if cfg is None or not await allow():
        return None

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    resp = None
    for fmt in (_response_format(cfg, schema), None):
        try:
            resp = await _one_shot(
                "json", cfg, messages,
                temperature=0.1, max_tokens=1024, timeout=timeout, response_format=fmt,
            )
            break
        except Exception as e:  # noqa: BLE001 — 先降约束，再降能力
            _log.warning("json_complete attempt failed (response_format=%s): %s", bool(fmt), e)
    if resp is None:
        return None

    content = resp.choices[0].message.content or ""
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
    call = dict(cfg)
    if model:
        provider = _facade._detect_provider(model, str(cfg.get("base") or ""))
        call["model"] = model
        call["litellm_model"] = _facade._to_litellm_model(
            model, provider, str(cfg.get("base") or "")
        )
    try:
        resp = await _one_shot(
            "chat", call, messages,
            temperature=temperature, max_tokens=1024, timeout=timeout,
        )
        return resp.choices[0].message.content
    except Exception as e:  # noqa: BLE001 — 降级路径
        _log.warning("litellm.chat_failed: %s", e)
        return None
