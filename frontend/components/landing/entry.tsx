"use client";

import { useEffect, useState, type ReactNode } from "react";
import { workspaceStatus } from "../../lib/api/workspace-status";
import { WorkspaceLoading } from "../workspace/loading";
import { Landing } from "./landing";

export function Entry({ chinese, researchOnly }: { chinese: boolean; researchOnly: boolean }) {
  const [workspace, setWorkspace] = useState<ReactNode>(null);
  useEffect(() => {
    let entered = false;
    let live = true;
    function sync() {
      if (!location.hash) {
        // Workspace identity, queues and streaming tasks live for the document lifetime.
        // Returning home must discard them before another entry.
        if (entered) location.reload();
        return;
      }
      if (entered) return;
      entered = true;
      window.scrollTo(0, 0);
      setWorkspace(<WorkspaceLoading />);
      void Promise.all([workspaceStatus(), import("../workspace/workspace")])
        .then(([state, { Workspace }]) => {
          if (live) setWorkspace(<Workspace {...state} researchOnly={researchOnly} />);
        })
        .catch(() => {
          if (live) setWorkspace(
            <button className="secondary" onClick={() => location.reload()}>Retry · 重试</button>,
          );
        });
    }
    sync();
    window.addEventListener("hashchange", sync);
    return () => {
      live = false;
      window.removeEventListener("hashchange", sync);
    };
  }, [researchOnly]);
  return workspace ?? <Landing chinese={chinese} researchOnly={researchOnly} />;
}
