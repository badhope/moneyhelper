import { describe, expect, it } from "vitest";
import { streamingBodyProps, streamingStatusProps } from "./chat-a11y";

describe("chat streaming aria-live props", () => {
  it("流式时正文为 polite live region 且标记 busy", () => {
    expect(streamingBodyProps(true)).toEqual({
      "aria-live": "polite",
      "aria-atomic": "false",
      "aria-busy": true,
    });
  });

  it("完成后不残留 live region 属性，避免历史消息被反复朗读", () => {
    expect(streamingBodyProps(false)).toEqual({});
    expect(streamingStatusProps(false)["aria-live"]).toBeUndefined();
  });
});
