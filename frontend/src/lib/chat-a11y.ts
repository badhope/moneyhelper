/** 聊天流无障碍属性：流式生成时让屏幕阅读器礼貌播报增量文本，完成后关闭 live 避免重读历史。 */
export function streamingBodyProps(streaming: boolean) {
  return streaming
    ? ({ "aria-live": "polite", "aria-atomic": "false", "aria-busy": true } as const)
    : ({} as const);
}

export function streamingStatusProps(streaming: boolean) {
  return { "aria-live": streaming ? ("polite" as const) : undefined, "aria-atomic": true as const };
}
