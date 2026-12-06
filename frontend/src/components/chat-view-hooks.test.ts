import { describe, expect, it } from "vitest";
import { mapRunsToMessages, streamEventPatch } from "./chat-view-hooks";
import type { RunRecord } from "@/lib/types";
import type { StepInfo } from "@/components/ChatMessageBubble";
import type { AgentToolStep } from "@/lib/types";

/** 构造 streamEventPatch 适用的累加器（类型与源码参数类型对齐） */
function makeAcc() {
  return {
    text: "",
    steps: [] as StepInfo[],
    tools: [] as AgentToolStep[],
    thinking: [] as string[],
    agentStatus: undefined as "running" | "done" | undefined,
  };
}

/** 构造最小 RunRecord：只填 mapRunsToMessages 需要的字段 */
function makeRun(over: Partial<RunRecord>): RunRecord {
  return {
    id: over.id ?? 1,
    thread_id: over.thread_id ?? "thread-test",
    question: over.question ?? "测试问题",
    answer: over.answer ?? "测试回答",
    level: over.level ?? "L1 洞察",
    flags: over.flags ?? [],
    created_at: over.created_at ?? "2026-01-01T00:00:00Z",
    route: over.route ?? "general",
    route_reason: over.route_reason ?? "",
    llm: over.llm,
    tools: over.tools ?? [],
    steps: over.steps ?? [],
    actions: over.actions ?? [],
    attachments: over.attachments ?? [],
    sources: over.sources ?? [],
    stopped: over.stopped,
    feedback_rating: over.feedback_rating ?? 0,
    feedback_reason: over.feedback_reason ?? "",
    plan: over.plan,
  };
}

describe("mapRunsToMessages", () => {
  it("stopped=1 的历史回答还原 stopped 标记", () => {
    const msgs = mapRunsToMessages([makeRun({ id: 9, stopped: 1 })]);
    const asst = msgs.find((m) => m.role === "assistant");
    expect(asst!.stopped).toBe(true);
    const normal = mapRunsToMessages([makeRun({ id: 10 })]);
    expect(normal.find((m) => m.role === "assistant")!.stopped).toBeUndefined();
  });

  it("空输入返回空数组", () => {
    expect(mapRunsToMessages([])).toEqual([]);
  });

  it("按 ID 倒序（最新在前）：输入 [1,2] → 输出 Q2 在 Q1 之前", () => {
    const runs = [
      makeRun({ id: 1, question: "Q1", answer: "A1" }),
      makeRun({ id: 2, question: "Q2", answer: "A2" }),
    ];
    const msgs = mapRunsToMessages(runs);
    expect(msgs).toHaveLength(4);
    // reverse(): id=2 最新 → 最先输出
    expect(msgs[0].role).toBe("user");
    expect(msgs[0].text).toBe("Q2");
    expect(msgs[1].role).toBe("assistant");
    expect(msgs[1].text).toBe("A2");
    expect(msgs[2].role).toBe("user");
    expect(msgs[2].text).toBe("Q1");
    expect(msgs[3].role).toBe("assistant");
    expect(msgs[3].text).toBe("A1");
  });

  it("历史回答还原工具执行轨迹（而不是只剩工具名）", () => {
    const runs = [makeRun({
      id: 88,
      tools: ["get_market_view"],
      steps: [{ name: "get_market_view", args: { account: "all" }, summary: "总市值 10 万", status: "error", duration_ms: 87 }],
    })];
    const a = mapRunsToMessages(runs)[1];
    expect(a.tools).toHaveLength(1);
    expect(a.tools?.[0].name).toBe("get_market_view");
    expect(a.tools?.[0].summary).toBe("总市值 10 万");
    expect(a.tools?.[0].args).toEqual({ account: "all" });
    expect(a.tools?.[0].status).toBe("error");
    expect(a.tools?.[0].duration_ms).toBe(87);
  });

  it("历史回答还原当轮执行计划（含勾选状态）", () => {
    const msgs = mapRunsToMessages([
      makeRun({
        plan: [
          { id: "s1", label: "查持仓", detail: "", status: "done" },
          { id: "s2", label: "写结论", detail: "", status: "pending" },
        ],
      }),
    ]);
    const asst = msgs.find((m) => m.role === "assistant");
    expect(asst?.plan?.steps[1]).toMatchObject({ label: "写结论", status: "pending" });
  });

  it("没有计划的老记录不渲染计划卡", () => {
    const msgs = mapRunsToMessages([makeRun({})]);
    expect(msgs.find((m) => m.role === "assistant")?.plan).toBeUndefined();
  });

  it("assistant 消息携带 runId / meta", () => {
    const runs = [makeRun({ id: 42, answer: "meta-test" })];
    const msgs = mapRunsToMessages(runs);
    const a = msgs[1];
    expect(a.runId).toBe(42);
    expect(a.meta?.answer).toBe("meta-test");
  });

  it("user 消息不带 runId", () => {
    const msgs = mapRunsToMessages([makeRun({ id: 9 })]);
    expect(msgs[0].runId).toBeUndefined();
  });

  it("assistant 消息携带回答依据和已保存反馈", () => {
    const runs = [makeRun({
      id: 77,
      sources: [
        { kind: "knowledge", title: "预算说明.txt", attachment_id: 3 },
        { kind: "web", title: "example.com", url: "https://example.com/a" },
      ],
      feedback_rating: -1,
      feedback_reason: "数字不对",
    })];
    const a = mapRunsToMessages(runs)[1];
    expect(a.sources).toHaveLength(2);
    expect(a.sources?.[0].attachment_id).toBe(3);
    expect(a.feedbackRating).toBe(-1);
    expect(a.feedbackReason).toBe("数字不对");
  });

  it("user 消息携带已发送附件引用", () => {
    const runs = [makeRun({
      id: 11,
      attachments: [{ id: 7, filename: "note.md", kind: "text" }],
    })];
    const msgs = mapRunsToMessages(runs);
    expect(msgs[0].attachments).toEqual([
      { id: 7, filename: "note.md", kind: "text" },
    ]);
  });
});

describe("streamEventPatch", () => {
  it("累加器初始状态为空", () => {
    const acc = makeAcc();
    expect(acc.text).toBe("");
  });

  it("token 事件追加到 text 并返回 patch", () => {
    const acc = { ...makeAcc(), text: "你好" };
    const patch = streamEventPatch(acc, { type: "token", data: { content: "世界" } });
    expect(acc.text).toBe("你好世界");
    expect(patch).toEqual({ text: "你好世界" });
  });

  it("text 事件兼容旧 delta 格式", () => {
    const acc = { ...makeAcc(), text: "前缀" };
    const patch = streamEventPatch(acc, { type: "text", delta: "后缀" });
    expect(acc.text).toBe("前缀后缀");
    expect(patch).toEqual({ text: "前缀后缀" });
  });

  it("plan 事件更新 plan 字段", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, {
      type: "plan",
      data: { steps: [{ id: "1", label: "分析" }], mode: "deterministic", route: "market" },
    });
    expect(patch!.plan?.steps[0].label).toBe("分析");
    expect(patch!.plan?.route).toBe("market");
  });

  it("final 事件带上回答依据", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, {
      type: "final",
      answer: "见 https://example.com/a",
      level: "L1",
      route: "general",
      route_reason: "",
      metrics: {},
      flags: [],
      llm: "llm",
      tools: [],
      actions: [],
      sources: [{ kind: "web", title: "example.com", url: "https://example.com/a" }],
    });
    expect(patch!.sources?.[0].title).toBe("example.com");
  });

  it("tool 事件首次出现时 push 新工具", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, {
      type: "tool",
      data: { id: "t1", name: "get_quote", status: "running", summary: "查询中" },
    });
    expect(acc.tools).toHaveLength(1);
    expect(acc.tools[0].name).toBe("get_quote");
    expect(acc.tools[0].status).toBe("running");
    expect(patch).toEqual({ tools: acc.tools });
  });

  it("tool 事件更新已有工具状态（同 id 不重复 push）", () => {
    const acc = makeAcc();
    streamEventPatch(acc, { type: "tool", data: { id: "t1", status: "running" } });
    const patch = streamEventPatch(acc, { type: "tool", data: { id: "t1", status: "done", summary: "完成" } });
    expect(acc.tools).toHaveLength(1);
    expect(acc.tools[0].status).toBe("done");
    expect(acc.tools[0].summary).toBe("完成");
    expect(patch).toEqual({ tools: acc.tools });
  });

  it("同一工具同时发 tool 与 agent_step 时不会重复计数", () => {
    const acc = makeAcc();
    streamEventPatch(acc, {
      type: "tool",
      data: { id: "t1", name: "get_market_view", status: "done", summary: "总市值 0 元", duration_ms: 12 },
    });
    const patch = streamEventPatch(acc, {
      type: "agent_step",
      name: "get_market_view",
      args: {},
      summary: "总市值 0 元",
    });
    expect(patch).toBeNull();
    expect(acc.tools).toHaveLength(1);
  });

  it("step 事件 phase=done 时 push 步骤", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "step", id: "s1", phase: "done", label: "分类", detail: "action" });
    expect(acc.steps).toHaveLength(1);
    expect(acc.steps[0].label).toBe("分类");
    expect(patch).toEqual({ steps: [...acc.steps] });
  });

  it("step 事件 phase != done 时不 push", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "step", id: "s1", phase: "start", label: "分类", detail: "" });
    expect(acc.steps).toHaveLength(0);
    expect(patch).toBeNull();
  });

  it("thinking 事件追加思考内容", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "thinking", data: { content: "正在推理..." } });
    expect(acc.thinking).toEqual(["正在推理..."]);
    expect(patch).toEqual({ thinking: ["正在推理..."] });
  });

  it("agent 事件更新 agentStatus", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "agent", data: { status: "running" } });
    expect(acc.agentStatus).toBe("running");
    expect(patch).toEqual({ agentStatus: "running" });
  });

  it("final 事件设置最终 answer + meta", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, {
      type: "final",
      answer: "结论：建议持有",
      level: "L2 决策",
      route: "action",
      route_reason: "风控通过",
      metrics: { confidence: 0.9 },
      flags: [{ code: "OK", text: "健康" }],
      llm: "llm",
      tools: ["get_quote"],
      actions: [{ tab: "features" }],
    });
    expect(patch!.text).toBe("结论：建议持有");
    expect(patch!.meta?.level).toBe("L2 决策");
    expect(patch!.meta?.route).toBe("action");
    expect(patch!.actions?.[0]?.tab).toBe("features");
  });

  it("final 事件 stopped=true 标记部分回答", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "final", answer: "已停止生成。", stopped: true });
    expect(patch!.stopped).toBe(true);
    const normal = streamEventPatch(makeAcc(), { type: "final", answer: "完整回答" });
    expect(normal!.stopped).toBeUndefined();
  });

  it("final 事件 pending_token 产生 pending", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "final", answer: "待确认", pending_token: "tok123", pending_summary: "买 100 股" });
    expect(patch!.pending?.token).toBe("tok123");
    expect(patch!.pending?.summary).toBe("买 100 股");
  });

  it("error 事件返回 error patch", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "error", message: "模型超时" });
    expect(patch).toEqual({ error: "模型超时" });
  });

  it("未知事件返回 null", () => {
    const acc = makeAcc();
    const patch = streamEventPatch(acc, { type: "unknown_event" });
    expect(patch).toBeNull();
  });
});
