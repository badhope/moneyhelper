"""LiteLLM 兼容客户端：把 acompletion 包装成 openai SDK 形态，供 agent 复用。

从 llm.py 拆出。client 单例按「模型+端点+密钥哈希+超时」做指纹，
换 key 必须重建，否则表现为"改了 key 仍 401，重启才好"。
"""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any

import litellm

from .llm_catalog import _PROVIDER_PREFIX
from .logging_utils import get_logger

_log = get_logger("llm")

class _CompatClient:
    """形态上兼容 openai.AsyncOpenAI，内部委托 LiteLLM。
    agent.py 的 run_agent() 直接 `await client.chat.completions.create(...)` 即可。

    注意：LiteLLM acompletion() 不是 100% 兼容 OpenAI SDK 的响应对象，
    但 agent.py 只用到了 resp.choices[0].message.tool_calls / .content，这两个字段
    LiteLLM 返回的对象都有（choices[0].message 是 ChatCompletionMessage 形态）。
    """

    def __init__(self, cfg: dict[str, Any], timeout: float | None = None) -> None:
        self._cfg = cfg
        self._timeout = llm_timeout(timeout)
        self.chat = _CompatChat(cfg, self._timeout)

class _CompatChat:
    def __init__(self, cfg: dict[str, Any], timeout: float) -> None:
        self._cfg = cfg
        self._timeout = timeout
        self.completions = _CompatCompletions(cfg, timeout)

class _CompatCompletions:
    def __init__(self, cfg: dict[str, Any], timeout: float) -> None:
        self._cfg = cfg
        self._timeout = timeout

    async def create(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> Any:
        """透传到 litellm.acompletion()，保持 OpenAI SDK 调用形态。"""
        # 预算闸：agent 入口已检查，这里是兜底（并发/重试绕过入口时不再烧钱）
        from .llm_budget import allow

        if not await allow():
            raise RuntimeError("AI_QUOTA_EXCEEDED")
        cfg = self._cfg
        call_model = cfg["litellm_model"]
        call_model_arg = model or call_model
        if "/" not in call_model_arg:
            call_model_arg = (
                f"{_PROVIDER_PREFIX.get(cfg['provider'], 'openai')}/{call_model_arg}"
            )

        # 端点/密钥/重试/超时统一取自 llm_stream._kwargs，工具循环不另起一套
        from .context import count_tokens
        from .llm_stream import _kwargs, _trace

        # 工具 schema 也占窗口：40 个工具的 JSON 是几千 token，不预留在压缩里就会把它们挤掉
        tool_reserve = sum(count_tokens(str(t)) for t in tools) if tools else 0
        trim: dict[str, int] = {}

        # 调用方可按次覆盖重试/超时（首轮带图探测用 45s、不重试，避免端点挂住）
        litellm_kwargs = _kwargs(
            cfg,
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=kwargs.get("timeout") or self._timeout,
            stream=stream,
            retries=kwargs.get("num_retries", 2),
            reserve=tool_reserve,
            trim_out=trim,
        )
        litellm_kwargs["model"] = call_model_arg
        if tools:
            litellm_kwargs["tools"] = tools
            litellm_kwargs["tool_choice"] = tool_choice
            # LiteLLM 1.106 在"带 tools"时会无条件导入它自己的 MCP 网关
            # （litellm.proxy._experimental.mcp_server），该模块引用 mcp>=2 才有的
            # CacheableResult；而本项目必须锁 mcp 1.30（fastmcp 2.x 要求 <2.0，
            # mcp 2.x 又会把 starlette 拉到 1.x 顶掉 fastapi 0.115）。
            # 两条依赖无法同时满足，因此显式跳过这条我们根本不用的分支——
            # 否则任何 function calling 调用都会 ImportError，工具链路整体失效。
            litellm_kwargs["_skip_mcp_handler"] = True
        if max_tokens:
            litellm_kwargs["max_tokens"] = max_tokens

        started = time.monotonic()
        if stream:
            # 流式：返回 LiteLLM 的异步 chunk 迭代器
            # 每次迭代产出 OpenAI-compatible chunk: chunk.choices[0].delta.content
            # 包一层 _TracedStream：旧实现流式调用没有任何追踪（终答是每轮最大的一笔 token，
            # 却既不进 llm_calls 也不进预算统计）。流结束 / close() / 异常时补记一条。
            try:
                raw_stream = await litellm.acompletion(**litellm_kwargs)
            except Exception as e:
                await _trace("tool", cfg, None, started, status="failed", error=str(e), trim=trim)
                raise
            return _TracedStream(raw_stream, cfg, started, trim)

        # 非流式（工具决策轮）：记一条调用事实，供"钱花在哪/为什么慢"面板使用
        try:
            response = await litellm.acompletion(**litellm_kwargs)
        except Exception as e:
            await _trace("tool", cfg, None, started, status="failed", error=str(e), trim=trim)
            raise
        await _trace("tool", cfg, response, started, trim=trim)
        return response


class _TracedStream:
    """包一层 LiteLLM 异步流：原样吐 chunk，流结束时补记一条 llm_calls（含 usage）。

    usage 取流里最后一枚非空 chunk.usage（_kwargs(stream=True) 已带
    stream_options={"include_usage": True}；端点不认时没有 usage，就记 0 token）。
    """

    def __init__(self, stream: Any, cfg: dict[str, Any], started: float, trim: dict[str, int]) -> None:
        self._stream = stream
        self._cfg = cfg
        self._started = started
        self._trim = trim
        self._usage: Any = None
        self._traced = False
        self._failed = False
        self._error = ""

    async def _trace_once(self) -> None:
        if self._traced:
            return
        self._traced = True
        from .llm_stream import _trace

        await _trace(
            "tool", self._cfg, None, self._started,
            status="failed" if self._failed else "ok",
            error=self._error, usage=self._usage, trim=self._trim,
        )

    def __aiter__(self) -> _TracedStream:
        return self

    async def __anext__(self) -> Any:
        try:
            chunk = await self._stream.__anext__()
        except StopAsyncIteration:
            await self._trace_once()
            raise
        except Exception as exc:  # noqa: BLE001 — 原样抛给调用方降级，但要记一笔失败
            self._failed = True
            self._error = str(exc)[:200]
            await self._trace_once()
            raise
        u = getattr(chunk, "usage", None)
        if u is not None:
            self._usage = u
        return chunk

    async def close(self) -> None:
        close = getattr(self._stream, "close", None)
        if callable(close):
            try:
                await close()
            except Exception:  # noqa: BLE001 — 关闭失败不掩盖主流程
                pass
        await self._trace_once()

    async def aclose(self) -> None:
        await self.close()

    def __getattr__(self, item: str) -> Any:
        return getattr(self._stream, item)


def llm_timeout(explicit: float | None = None) -> float:
    """单次模型调用超时（秒）。

    为什么必须可配：本地 CPU 跑 2B 模型时，7k token 的 prefill 就要 3 分钟，
    写死 60s 会让每一轮都超时、整轮降级成模板——看起来像"模型不会调工具"，
    实际是请求根本没跑完。云端小模型不需要改；自托管大 prompt 才需要调大。
    LLM_TIMEOUT 取值范围夹到 [5, 600]，防手滑写成 0 或 10^6。
    """
    if explicit is not None:
        return max(5.0, min(float(explicit), 600.0))
    raw = os.getenv("LLM_TIMEOUT", "").strip()
    try:
        return max(5.0, min(float(raw), 600.0)) if raw else 60.0
    except ValueError:
        _log.warning("LLM_TIMEOUT 不是数字，已按默认 60s 处理")
        return 60.0


def llm_tool_limit() -> int:
    """单轮暴露给模型的工具数上限（0 = 不限制，保持历史行为）。

    小模型（2B 级）在 40 个工具的 schema 下会放弃选择、直接凭上下文作答；
    压到个位数后能稳定命中正确工具。云端大模型不需要这个开关。
    上限夹到 [0, 40]，避免手滑写成巨大值等于关闭。
    """
    raw = os.getenv("LLM_TOOL_LIMIT", "").strip()
    if not raw:
        return 0
    try:
        return max(0, min(int(raw), 40))
    except ValueError:
        _log.warning("LLM_TOOL_LIMIT 不是整数，已按 0（不限制）处理")
        return 0


def _sdk(cfg: dict[str, Any], timeout: float | None = None) -> _CompatClient:
    """构造兼容客户端（供 agent.py 使用：保持 client.chat.completions.create(...) 调用形态）。"""
    return _CompatClient(cfg, timeout)

_client_singleton: _CompatClient | None = None

_client_singleton_cfg_key: str | None = None

def _get_client(cfg: dict[str, Any], timeout: float | None = None) -> _CompatClient:
    """获取/重建兼容 client（配置变更时重建）。

    指纹必须包含 api_key：用户在设置页换了密钥但模型名与端点没变时，
    旧逻辑会复用带旧 key 的客户端，表现为"改了 key 仍 401，重启才好"。
    只取 key 的哈希前 8 位参与指纹，避免把明文密钥留在内存字符串里到处传。
    """
    global _client_singleton, _client_singleton_cfg_key
    key_hash = hashlib.sha256(str(cfg.get("key") or "").encode()).hexdigest()[:8]
    resolved = llm_timeout(timeout)
    key = f"{cfg['litellm_model']}:{cfg.get('base', '')}:{key_hash}:{resolved}"
    if _client_singleton is None or _client_singleton_cfg_key != key:
        _client_singleton = _sdk(cfg, resolved)
        _client_singleton_cfg_key = key
    return _client_singleton
