import { Wordmark } from "../shared/art";

export function WorkspaceLoading() {
  return (
    <div className="workspace-loading" role="status">
      <strong role="img" aria-label="PingAI">
        <Wordmark width={116} />
      </strong>
      <span lang="en">Loading workspace…</span>
      <span lang="zh-CN">正在加载工作区…</span>
    </div>
  );
}
