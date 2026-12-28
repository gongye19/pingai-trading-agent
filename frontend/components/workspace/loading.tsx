import { Mark } from "../shared/art";

export function WorkspaceLoading() {
  return (
    <div className="workspace-loading" role="status">
      <strong><Mark size={38} /> PingAI</strong>
      <span lang="en">Loading workspace…</span>
      <span lang="zh-CN">正在加载工作区…</span>
    </div>
  );
}
