"use client";

import { Activity, useEffect, useRef, useState } from "react";
import { workspaceStatus } from "../../lib/api/workspace-status";
import { WorkspaceLoading } from "../workspace/loading";
import { Landing } from "./landing";

async function loadWorkspace() {
  const [state, { Workspace }] = await Promise.all([
    workspaceStatus(),
    import("../workspace/workspace"),
  ]);
  return { state, Workspace };
}

export function Entry({ researchOnly }: { researchOnly: boolean }) {
  const [active, show] = useState(false);
  const loading = useRef<ReturnType<typeof loadWorkspace> | null>(null);
  const [runtime, ready] = useState<Awaited<ReturnType<typeof loadWorkspace>>>();
  const [failed, fail] = useState(false);
  useEffect(() => {
    function sync() {
      show(!!location.hash);
    }
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  useEffect(() => {
    if (!active || runtime) return;
    let live = true;
    window.scrollTo(0, 0);
    fail(false);
    // Back and Forward can both happen before the initial probe completes.
    loading.current ??= loadWorkspace();
    void loading.current.then(
      (workspace) => { if (live) ready(workspace); },
      () => {
        loading.current = null;
        if (live) fail(true);
      },
    );
    return () => { live = false; };
  }, [active, runtime]);
  return (
    <>
      <Activity mode={active ? "hidden" : "visible"}>
        <Landing researchOnly={researchOnly} />
      </Activity>
      {runtime ? (
        <runtime.Workspace {...runtime.state} researchOnly={researchOnly} active={active} />
      ) : active && (
        failed ? (
          <button className="secondary" onClick={() => location.reload()}>Retry · 重试</button>
        ) : <WorkspaceLoading />
      )}
    </>
  );
}
