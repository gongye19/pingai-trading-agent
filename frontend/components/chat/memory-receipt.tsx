import { useEffect, useState } from "react";
import { ApiError, research, undoMemory, type SavedMemory } from "../../lib/api/research";
import { useText } from "../shared/language";

export function MemoryReceipt({ memory }: { memory: SavedMemory }) {
  const tr = useText();
  const [state, set] = useState<"saved" | "busy" | "removed" | "changed" | "failed">("saved");
  const { id, version } = memory;

  // A historical receipt may refer to a version that was withdrawn in another session.
  useEffect(() => {
    let current = true;
    void research<{ version: number; enabled: boolean }>("memories/" + encodeURIComponent(id))
      .then((entry) => {
        if (current && (entry.version !== version || !entry.enabled)) set("changed");
      })
      .catch((error) => {
        if (current && error instanceof ApiError && error.status === 404) set("removed");
      });
    return () => {
      current = false;
    };
  }, [id, version]);

  async function undo() {
    set("busy");
    try {
      await undoMemory(memory);
      set("removed");
    } catch (e) {
      set(e instanceof ApiError && e.status === 409 ? "changed" : "failed");
    }
  }

  return (
    <div className="memory-receipt" role="status">
      {state === "removed" ? (
        tr("Memory withdrawn", "记忆已撤回")
      ) : state === "changed" ? (
        tr("Memory changed. This version cannot be undone.", "记忆已变更，无法撤回旧版本。")
      ) : (
        <>
          <span>
            {tr("Remembered", "已记住")} · {memory.body}
          </span>
          <button type="button" className="subtle" disabled={state === "busy"} onClick={undo}>
            {state === "busy" ? tr("Undoing…", "撤回中…") : tr("Undo", "撤回")}
          </button>
          {state === "failed" && (
            <small role="alert">
              {tr("Could not verify removal. Try again.", "未能确认撤回，请重试。")}
            </small>
          )}
        </>
      )}
    </div>
  );
}
