import type { Session, Turn } from "./sessions";

type Request = {
  id: string;
  controller: AbortController;
  phase: "reply" | "stopping" | "decision";
  previous?: string;
};

// React renders can lag a click. Reserve the session synchronously, and only
// replace a reply when the user actually saw that pending turn.
export class ChatRequests {
  private active = new Map<string, Request>();

  begin(sessionId: string, pending?: Turn, decision = false): Request | undefined {
    const old = this.active.get(sessionId);
    if (old?.id !== pending?.pending || (old && (decision || old.phase !== "reply"))) return;
    if (pending?.stopping || pending?.decision) return;
    const next: Request = {
      id: crypto.randomUUID(),
      controller: new AbortController(),
      phase: decision ? "decision" : old ? "stopping" : "reply",
      previous: old?.id,
    };
    this.active.set(sessionId, next);
    old?.controller.abort();
    return next;
  }

  stop(sessionId: string, id: string) {
    const current = this.active.get(sessionId);
    if (current?.id !== id || current.phase !== "reply") return false;
    current.phase = "stopping";
    current.controller.abort();
    return true;
  }

  finish(sessionId: string, id: string) {
    if (this.active.get(sessionId)?.id === id) this.active.delete(sessionId);
  }

  discard(sessionId: string, cancel: (id: string) => void) {
    const current = this.active.get(sessionId);
    if (current?.phase === "decision") return false;
    this.active.delete(sessionId);
    current?.controller.abort();
    if (current?.phase === "reply") cancel(current.id);
    return true;
  }

  dispose() {
    for (const request of this.active.values()) request.controller.abort();
    this.active.clear();
  }
}

export function guidance(pending: Turn) {
  const questions = [...(pending.priorQuestions ?? []), pending.question];
  // Keep the initial goal even in long chains of corrections.
  return questions.length > 12 ? [questions[0], ...questions.slice(-11)] : questions;
}

export function interrupt(session: Session, id: string): Session {
  return {
    ...session,
    turns: session.turns.map((t) =>
      t.pending === id
        ? { question: t.question, answer: "", evidence: "", interrupted: true, error: true }
        : t,
    ),
  };
}
