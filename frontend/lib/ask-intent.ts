// Workspace requests the browser answers itself, without a model call. Kept pure for tests.

const manageMemory =
  /^(?:请|帮我)?(?:忘掉|忘记|删除记忆|修改记忆|管理记忆|查看记忆|列出记忆|forget |list memories|manage memor|edit memor|delete memor)/i;
const remember = /^(?:请|帮我)?(?:记住|请记住|记一下|remember(?: that)?)\s*[：:,，]?\s*(.{1,600})$/i;

// "Remember …" proposes a memory for review; managing memories opens Settings.
export function memoryIntent(
  question: string,
): { kind: "manage" } | { kind: "remember"; body: string } | undefined {
  if (manageMemory.test(question)) return { kind: "manage" };
  const match = question.match(remember);
  if (match && !/[?？]$/.test(question)) return { kind: "remember", body: match[1] };
}

// The local demo recognises a few requests. With server tools the model decides instead.
export function localIntent(question: string, serverTools: boolean) {
  const tracking =
    !serverTools &&
    /帮我.{0,8}(关注|跟踪|监控)|每天.{0,10}(整理|收集|搜集|关注)|^(?:please )?(?:track|monitor|watch) /i.test(
      question,
    ) &&
    !/不要|别|取消|停止|不再|买入|卖出|回测|暂停|don't|stop|cancel/i.test(question);
  const wantsPaper =
    !serverTools &&
    /发布.{0,12}模拟|上模拟盘|publish.{0,12}paper/i.test(question) &&
    !/不要|取消|别|don't|do not|实盘|live/i.test(question);
  const requestRun =
    !tracking &&
    !wantsPaper &&
    /回测|测试一下|跑实验|backtest/i.test(question) &&
    !/不买|别买|不要|取消|停止|暂停|don't|cancel/i.test(question);
  return { tracking, wantsPaper, requestRun };
}
