/** 工作区内跨页签跳转：GlPage 的「报表」入口需要跳到同工作区的「财务报表 / 月度复盘」页签。 */
export const WORKSPACE_TAB_EVENT = "mh:workspace-tab";

export function requestWorkspaceTab(tab: string): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<string>(WORKSPACE_TAB_EVENT, { detail: tab }));
}
