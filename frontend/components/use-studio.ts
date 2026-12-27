import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { cryptoExample, markets, now, type Market } from "../lib/demo";
import { stockExample } from "../lib/stocks";
import { combine, workspaceKey } from "../lib/preferences";
import { syncSessions, type AccountData } from "../lib/persist";
import { restoreDrafts } from "../lib/board";
import { capEvents, migrateEvents } from "../lib/events";
import { localPart, withServer } from "../lib/ownership";
import { duration, prepare, settle, type Studio } from "../lib/studio";

// Workspace data: load once, persist every change, sync server-owned parts, settle demo runs.
export function useStudio(identity: AccountData) {
  const [seeds] = useState(() => ({
    stocks: prepare(stockExample, "stocks"),
    crypto: prepare(cryptoExample, "crypto"),
  }));
  const [example] = useState(() => combine(seeds.stocks, seeds.crypto));
  const [data, setData] = useState<Studio>(example);
  // Every writer passes through here, so the local event list stays bounded.
  const write: Dispatch<SetStateAction<Studio>> = useCallback(
    (next) => setData((prev) => capEvents(typeof next === "function" ? next(prev) : next)),
    [],
  );
  const [syncError, setSyncError] = useState(false);
  const [storageError, storageFail] = useState(false);
  const [loaded, load] = useState(false);
  const [asOf, setTime] = useState(Date.UTC(2026, 11, 25));
  const storageKey = identity.id ? workspaceKey + ":" + identity.id : workspaceKey;

  useEffect(() => {
    try {
      let initial: Studio & { read?: boolean };
      try {
        const saved =
          localStorage.getItem(storageKey) ??
          (identity.legacy ? localStorage.getItem(workspaceKey) : null);
        function legacy(m: Market) {
          const raw = identity.id && !identity.legacy ? null : localStorage.getItem(markets[m].storage);
          return raw ? { ...seeds[m], ...JSON.parse(raw) } : seeds[m];
        }
        initial = saved ? JSON.parse(saved) : combine(legacy("stocks"), legacy("crypto"));
      } catch {
        storageFail(true);
        initial = { ...example };
      }
      const { read, ...stored } = initial;
      // A new account keeps this browser's earlier chats until its first sync.
      const merged = identity.history?.version ? withServer(stored, identity.history) : stored;
      write({
        ...merged,
        sessions: merged.sessions?.map((s) => ({
          ...s,
          turns: s.turns.map((t) =>
            t.pending
              ? {
                  ...t,
                  pending: undefined,
                  error: true,
                  answer: "Request interrupted. Please try again.",
                }
              : t,
          ),
        })),
        deployments: restoreDrafts(merged.deployments),
        events: migrateEvents(merged.events, read),
      });
    } catch {
      storageFail(true);
    }
    load(true);
    setTime(Date.now());
  }, [seeds, storageKey, identity, example, write]);

  useEffect(() => {
    if (loaded && identity.enabled) syncSessions(data, setSyncError);
    if (loaded && !storageError)
      try {
        localStorage.setItem(storageKey, JSON.stringify(identity.enabled ? localPart(data) : data));
      } catch {
        storageFail(true);
      }
  }, [data, loaded, storageError, identity, storageKey]);

  // Demo runs finish on a local clock. Server runs report through polling instead.
  const due = Math.min(
    ...data.trials
      .filter((t) => t.state === "Running" && !t.remote)
      .map((t) => (t.started ?? 0) + duration),
  );
  useEffect(() => {
    if (!loaded || !Number.isFinite(due)) return;
    const timer = setTimeout(
      () => {
        const at = Date.now(),
          stamp = now();
        write((prev) => settle(prev, at, stamp));
      },
      Math.max(0, due - Date.now()) + 10,
    );
    return () => clearTimeout(timer);
  }, [due, loaded, write]);

  return { data, write, example, loaded, asOf, storageError, syncError };
}
