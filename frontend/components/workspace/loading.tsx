export function WorkspaceLoading() {
  return (
    <div className="workspace-loading" role="status">
      <strong>PingAI</strong>
      <span>Loading workspace… · 正在加载工作区…</span>
      <div aria-hidden="true"><i /><i /><i /><i /></div>
    </div>
  );
}
