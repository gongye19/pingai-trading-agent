import {
  useMemo,
  useCallback,
  useEffect,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import { markets, type Market } from "../../lib/local/demo";
import { emptyStudio, workspaceRecords } from "../../lib/workspace/workspace-records";
import { combine, workspaceKey } from "../../lib/workspace/preferences";
import { hydrate, syncSessions, type AccountData } from "../../lib/workspace/persist";
import { restoreChatTurn } from "../../lib/chat/sessions";
import { restoreDrafts } from "../../lib/local/board";
import { capEvents, migrateEvents } from "../../lib/workspace/events";
import { localPart } from "../../lib/workspace/ownership";
import { type Studio } from "../../lib/local/studio";

// Workspace data: load once, persist every change, sync server-owned parts.
export function useStudio(identity: AccountData) {
  const [data, setData] = useState<Studio>(emptyStudio);
  // Every writer passes through here, so the local event list stays bounded.
  const write: Dispatch<SetStateAction<Studio>> = useCallback(
    (next) => setData((prev) => capEvents(typeof next === "function" ? next(prev) : next)),
    [],
  );
  const [syncError, setSyncError] = useState(false);
  const [storageError, storageFail] = useState(false);
  const [loaded, load] = useState(false);
  const storageKey = identity.id ? workspaceKey + ":" + identity.id : workspaceKey;

  useEffect(() => {
    try {
      let initial: Studio & { read?: boolean };
      try {
        const saved =
          localStorage.getItem(storageKey) ??
          (identity.legacy ? localStorage.getItem(workspaceKey) : null);
        function legacy(m: Market) {
          const raw =
            identity.id && !identity.legacy ? null : localStorage.getItem(markets[m].storage);
          return raw ? { ...emptyStudio, ...JSON.parse(raw) } : emptyStudio;
        }
        initial = saved
          ? { ...emptyStudio, ...JSON.parse(saved) }
          : combine(legacy("stocks"), legacy("crypto"));
      } catch {
        storageFail(true);
        initial = emptyStudio;
      }
      const { read, ...stored } = initial;
      // A new account keeps this browser's earlier chats until its first sync.
      const merged = identity.history?.version ? hydrate(stored, identity.history) : stored;
      write({
        ...merged,
        sessions: merged.sessions?.map((s) => ({
          ...s,
          turns: s.turns.map(restoreChatTurn),
        })),
        deployments: restoreDrafts(merged.deployments),
        events: migrateEvents(merged.events, read),
      });
    } catch {
      storageFail(true);
    }
    load(true);
  }, [storageKey, identity, write]);

  useEffect(() => {
    if (loaded && identity.enabled) syncSessions(data, setSyncError);
    if (loaded && !storageError)
      try {
        localStorage.setItem(storageKey, JSON.stringify(identity.enabled ? localPart(data) : data));
      } catch {
        storageFail(true);
      }
  }, [data, loaded, storageError, identity, storageKey]);

  const records = useMemo(() => workspaceRecords(data), [data]);
  return { data: records, write, loaded, storageError, syncError };
}
