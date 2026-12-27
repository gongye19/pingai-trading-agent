import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Send, Sparkles } from "lucide-react";
import { ApiError } from "../../lib/api/research";
import {
  askAdvisor,
  checkedParameters,
  type Answers,
  type Advice,
  type Publication,
  type Turn,
} from "../../lib/api/strategy-advice";
import type { Trial } from "../../lib/local/studio";
import { ForwardForm, PublicationAccount, useOps } from "../operations/operations";
import { useText } from "../shared/language";

const empty: Answers = {
  executionMode: null,
  capital: null,
  usd: null,
  rulesConfirmed: false,
  durationConfirmed: false,
};

export function StrategyAdvisor({
  trial,
  report,
  done,
}: {
  trial: Trial;
  report: () => void;
  done: (mode: Publication["executionMode"]) => void;
}) {
  const tr = useText();
  const { offline, enabled, loading } = useOps();
  const plan = trial.remote!.plan;
  const [history, setHistory] = useState<Turn[]>([]);
  const [answers, setAnswers] = useState<Answers>(empty);
  const [question, setQuestion] = useState("");
  const [status, setStatus] = useState<Advice["status"]>();
  const [pending, setPending] = useState<string>();
  const [failure, setFailure] = useState<{ message: string; question: string; verify: boolean }>();
  const opening = useRef(false),
    lock = useRef(false);
  const log = useRef<HTMLDivElement>(null);
  const unavailable = offline || loading || !enabled;
  const disabled = unavailable || pending !== undefined;
  const parameters = checkedParameters(answers);
  const ready = status === "ready" && parameters && !question.trim() ? parameters : undefined;
  const testnet = answers.executionMode === "testnet";
  const verifyQuestion = tr(
    "Keep the backtested entry rules, direction and holding period. Track until I pause or stop. Check my selected mode and amounts for publication review.",
    "保留回测的入场规则、方向和持有期，持续到我暂停或停止。请核对所选模式与金额，确认是否可以准备发布复核。",
  );

  function update(patch: Partial<Answers>) {
    setAnswers((prev) => ({ ...prev, ...patch }));
    setStatus((previous) => (previous === "ready" ? undefined : previous));
    setFailure(undefined);
  }
  async function ask(text: string, verify = false) {
    if (lock.current || unavailable) return;
    lock.current = true;
    setPending(text);
    setFailure(undefined);
    setStatus(undefined);
    try {
      const result = await askAdvisor(
        trial.id,
        tr("en", "zh") as "en" | "zh",
        history,
        text,
        answers,
        verify,
      );
      setHistory((previous) => [...previous, { question: text, answer: result.answer }]);
      setStatus(result.status);
      setQuestion("");
    } catch (e) {
      const code = e instanceof ApiError ? e.status : 0;
      const message =
        code === 429
          ? tr("AI quota or capacity reached. Try later.", "AI 额度用尽或服务繁忙，请稍后重试。")
          : code === 409 || code === 404
            ? tr("This experiment changed. Check the report.", "实验已变化，请查看报告。")
            : code === 422
              ? tr("Check the amounts and message length.", "请核对金额与消息长度。")
              : tr(
                  "The advisor is unavailable. No publication was requested.",
                  "顾问暂时不可用，未申请发布。",
                );
      setFailure({ message, question: text, verify });
    } finally {
      lock.current = false;
      setPending(undefined);
    }
  }
  // Opening the dialog is an explicit move action. Never replay it on reconnect.
  useEffect(() => {
    if (opening.current) return;
    opening.current = true;
    void ask("");
  }, []);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [history, pending, failure]);

  const orderLimit = testnet ? 1000 : 10000000;
  const invalidAmount = !!answers.usd && !!answers.capital && answers.usd > answers.capital;
  const fields = (["capital", "usd"] as const).map((key) => (
    <label key={key}>
      {key === "capital"
        ? tr("Capital · USD", "本金 · 美元")
        : tr("Per order · USD", "单笔 · 美元")}
      <input
        type="number"
        name={key}
        inputMode="decimal"
        required
        min={key === "usd" && testnet ? 10 : 1}
        max={key === "usd" ? orderLimit : 10000000}
        step="0.01"
        value={answers[key] ?? ""}
        onChange={(event) =>
          update({
            [key]: Number.isFinite(event.target.valueAsNumber) ? event.target.valueAsNumber : null,
          })
        }
      />
    </label>
  ));

  return (
    <div className="strategy-advisor">
      <section className="advisor-chat">
        <div className="line">
          <strong>
            {plan.symbol} · {plan.name}
          </strong>
          <button className="subtle" onClick={report}>
            {tr("Backtest report", "回测报告")} <ArrowUpRight />
          </button>
        </div>
        <div
          role="log"
          ref={log}
          className="advisor-log"
          aria-label={tr("Advisor chat", "顾问对话")}
        >
          {history.map(({ question, answer }, i) => (
            <div key={i}>
              {question && <p className="advisor-question">{question}</p>}
              <p className="advisor-answer">
                <Sparkles size={16} />
                <span>{answer}</span>
              </p>
            </div>
          ))}
          {pending !== undefined && (
            <>
              {pending && <p className="advisor-question">{pending}</p>}
              <p role="status">
                {tr("Reviewing the backtest and your choices…", "正在核对回测规则和你的选择…")}
              </p>
            </>
          )}
          {failure && (
            <p role="alert">
              {failure.message}{" "}
              <button
                disabled={disabled}
                className="secondary"
                onClick={() => void ask(failure.question, failure.verify)}
              >
                {tr("Retry", "重试")}
              </button>
            </p>
          )}
          {status === "retest" && (
            <p className="advisor-reset">
              {tr("Rule changes require a new backtest.", "变更规则需要重新回测。")}
              <button className="secondary" onClick={report}>
                {tr("Open report", "查看报告")}
              </button>
            </p>
          )}
        </div>
        <form
          className="advisor-compose"
          onSubmit={(event) => {
            event.preventDefault();
            if (question.trim()) void ask(question.trim());
          }}
        >
          <textarea
            aria-label={tr("Reply to advisor", "回复顾问")}
            maxLength={1000}
            rows={2}
            placeholder={tr("Reply or ask about this rule…", "回复顾问，或询问这条策略的规则…")}
            disabled={disabled || !!ready}
            value={question}
            onChange={(e) => {
              setQuestion(e.target.value);
              setFailure(undefined);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <button
            className="primary"
            disabled={disabled || !question.trim()}
            aria-label={tr("Send", "发送")}
          >
            <Send />
          </button>
        </form>
        <small>
          {tr(
            "AI can clarify settings. Only you can approve tracking.",
            "AI 仅协助澄清参数，只有你能批准启动。",
          )}
        </small>
      </section>
      <section className="advisor-settings">
        <strong>{tr("Tracking settings", "跟踪设置")}</strong>
        <div className="advisor-rule">
          <b>
            {plan.side === "short" ? tr("Short", "做空") : tr("Long", "做多")} ·{" "}
            {tr("Hold", "持有")} {plan.hold} {tr("sessions", "交易日")}
          </b>
          <p>{plan.condition}</p>
          <small>
            {plan.crossing
              ? tr("First session of each signal", "每次连续满足条件的首日触发")
              : tr("Each qualifying session", "每个满足条件的交易日")}
          </small>
        </div>
        {ready ? (
          <>
            <p>
              {ready.executionMode === "testnet" ? "Testnet" : tr("Simulation only", "仅模拟")} ·{" "}
              {tr("Capital", "本金")} ${ready.capital} · {tr("Per order", "单笔")} ${ready.usd}
            </p>
            <p>{tr("Runs until paused or stopped.", "持续运行至暂停或停止。")}</p>
            <ForwardForm
              trial={trial}
              publication={ready}
              edit={() => setStatus(undefined)}
              done={() => done(ready.executionMode)}
            />
          </>
        ) : (
          <fieldset disabled={disabled}>
            <label className="advisor-check">
              <input
                type="checkbox"
                checked={answers.rulesConfirmed}
                onChange={(e) => update({ rulesConfirmed: e.target.checked })}
              />
              {tr("Keep the tested rule, direction and hold.", "沿用回测指标、方向和持有期。")}
            </label>
            <label className="advisor-check">
              <input
                type="checkbox"
                checked={answers.durationConfirmed}
                onChange={(e) => update({ durationConfirmed: e.target.checked })}
              />
              {tr("Track until I pause or stop.", "持续跟踪至我暂停或停止。")}
            </label>
            <div
              className="execution-modes"
              role="group"
              aria-label={tr("Execution mode", "执行模式")}
            >
              <button
                aria-pressed={answers.executionMode === "simulation"}
                onClick={() => update({ executionMode: "simulation" })}
              >
                {tr("Simulation only", "仅模拟")}
              </button>
              <button aria-pressed={testnet} onClick={() => update({ executionMode: "testnet" })}>
                Testnet
              </button>
            </div>
            {testnet ? (
              <>
                <small>
                  {tr(
                    "Automatic Testnet orders after approval · $10–1,000 per order.",
                    "本人批准后可自动向 Testnet 下单，每笔 10–1,000 美元。",
                  )}
                </small>
                <PublicationAccount />
              </>
            ) : (
              <small>
                {answers.executionMode
                  ? tr(
                      "Virtual funds only. No exchange orders.",
                      "仅使用虚拟资金，不向交易所下单。",
                    )
                  : tr("Choose a mode. No orders by default.", "请选择执行模式。默认不发单。")}
              </small>
            )}
            <div className="op-fields">{fields}</div>
            <button
              className="subtle"
              onClick={() => update({ capital: plan.capital, usd: plan.amount })}
            >
              {tr("Use backtest amounts", "沿用回测金额")} · ${plan.capital} / ${plan.amount}
            </button>
            {invalidAmount && (
              <p role="alert">{tr("Per order exceeds capital.", "单笔金额不能超过本金。")}</p>
            )}
            {!parameters &&
              answers.rulesConfirmed &&
              answers.durationConfirmed &&
              answers.executionMode &&
              !invalidAmount && (
                <small>
                  {tr(
                    "Enter both amounts within range, to two decimal places.",
                    "请填写范围内的本金与单笔金额，最多两位小数。",
                  )}
                </small>
              )}
            <button
              className="primary"
              disabled={!parameters || !!question.trim() || status === "retest"}
              onClick={() => void ask(verifyQuestion, true)}
            >
              <Sparkles />
              {tr("Check with AI", "请 AI 核对")}
            </button>
          </fieldset>
        )}
        {unavailable && (
          <p role="alert">
            {tr("Workspace unavailable. Tracking cannot start.", "工作区不可用，无法启动。")}
          </p>
        )}
      </section>
    </div>
  );
}
