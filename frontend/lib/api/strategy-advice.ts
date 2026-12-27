import { ApiError, research } from "./research";

export type Publication = { executionMode: "testnet" | "simulation"; capital: number; usd: number };
export type Answers = {
  rulesConfirmed: boolean;
  durationConfirmed: boolean;
  executionMode: Publication["executionMode"] | null;
  capital: number | null;
  usd: number | null;
};
export type Turn = { question: string; answer: string };
export type Advice = {
  answer: string;
  status: "clarify" | "ready" | "retest";
  missing: ("rules" | "duration" | "executionMode" | "capital" | "usd")[];
};

export function checkedParameters(input: Answers): Publication | undefined {
  const { rulesConfirmed, durationConfirmed, executionMode, capital, usd } = input;
  if (
    !rulesConfirmed ||
    !durationConfirmed ||
    !executionMode ||
    !capital ||
    !usd ||
    ![capital, usd].every(
      (value) =>
        Number.isFinite(value) &&
        value >= 1 &&
        value <= 10000000 &&
        Number(value.toFixed(2)) === value,
    ) ||
    usd > capital ||
    (executionMode === "testnet" && (usd < 10 || usd > 1000))
  )
    return;
  return { executionMode, capital, usd };
}

export async function askAdvisor(
  target: string,
  language: "en" | "zh",
  history: Turn[],
  question: string,
  answers: Answers,
  reviewRequested = false,
) {
  const result = await research<Advice>("strategy/advice", "POST", {
    target,
    language,
    history: history.slice(-8),
    question,
    ...answers,
    ...(reviewRequested ? { reviewRequested: true } : {}),
  });
  if (
    !result ||
    typeof result.answer !== "string" ||
    !result.answer.trim() ||
    !["clarify", "ready", "retest"].includes(result.status) ||
    !Array.isArray(result.missing) ||
    (result.status === "ready" &&
      (!reviewRequested || result.missing.length || !checkedParameters(answers)))
  )
    throw new ApiError(502, "");
  return result;
}
