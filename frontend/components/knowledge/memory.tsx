import { createContext, useState } from "react";
import { research } from "../../lib/api/research";
import { type Identity } from "../../lib/workspace/persist";
import type { Turn } from "../../lib/chat/sessions";
import { useText } from "../shared/language";

export const IdentityContext = createContext<Identity>({ enabled: false });
export function MemoryEvidence({ refs }: { refs: NonNullable<Turn["recall"]> }) {
  const tr = useText(),
    [items, show] = useState<string[]>([]);
  return (
    <div className="memory-evidence">
      <button
        className="subtle"
        onClick={async () =>
          show(
            await Promise.all(
              refs.map(async (r) => {
                try {
                  const entry = await research<{ enabled: boolean; version: number; body: string }>(
                    "memories/" + r.id,
                  );
                  if (entry.enabled && entry.version === r.version) return entry.body;
                } catch {}
                return tr("Edited, paused or deleted", "已修改、停用或删除");
              }),
            ),
          )
        }
      >
        {tr("Memories used", "引用记忆")} · {refs.length}
      </button>
      {items.map((item, i) => (
        <p key={i}>{item}</p>
      ))}
    </div>
  );
}
