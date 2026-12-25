import { checkApi } from "../lib/api";

export const dynamic = "force-dynamic";

export default async function Home() {
  const state = await checkApi();
  const messages = {
    ready: "API 已连接",
    offline: "API 暂时不可用",
    unexpected: "API 配置与测试环境不符",
  };
  return (
    <main>
      <header>
        <svg viewBox="0 0 32 32" width="34" height="34" fill="currentColor" aria-hidden="true">
          <path d="M2 21h7v9H2zM12 12h7v18h-7zM22 2h7v28h-7z" />
        </svg>
        PingAI
      </header>
      <h1>投资策略工作区</h1>
      <p>开发环境 · 仅用于检查服务连接</p>
      <dl>
        <div><dt>后端服务</dt><dd data-state={state}>{messages[state]}</dd></div>
        <div><dt>交易环境</dt><dd>{state === "ready" ? "Hyperliquid 测试网" : "未确认"}</dd></div>
        <div><dt>交易操作</dt><dd>未开放</dd></div>
      </dl>
      <a href="/">重新检查 <span aria-hidden="true">↻</span></a>
    </main>
  );
}
