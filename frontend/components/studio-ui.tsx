import { useText } from "./language";
import { useState } from "react";
import { ArrowUp, FlaskConical, Radio, Sparkles } from "lucide-react";

export function IdeaBox({
  research = false,
  examples,
  submit,
}: {
  research?: boolean;
  examples: string[];
  submit: (idea: string) => void;
}) {
  const tr = useText();
  const [value, set] = useState("");
  const Icon = research ? Radio : FlaskConical;
  return (
    <section className={"idea-box " + (research ? "research" : "")}>
      <svg className="contours" viewBox="0 0 470 174" preserveAspectRatio="none" aria-hidden="true">
        {Array.from({ length: 22 }, (_, i) =>
          research ? (
            <ellipse
              key={i}
              cx="348"
              cy="83"
              rx={i * 12 + 5}
              ry={i * 8 + 5}
              transform="rotate(-22 348 83)"
            />
          ) : (
            <path
              key={i}
              d={
                "M0 " +
                (134 + i * 5) +
                " C130 " +
                (144 - i * 3) +
                " 124 " +
                (16 + i * 8) +
                " 230 " +
                (62 + i * 4) +
                " S364 " +
                (-60 + i * 7) +
                " 490 " +
                (36 + i * 6)
              }
            />
          ),
        )}
      </svg>
      <div className="idea-title">
        <Icon size={21} />
        <h2>{research ? tr("What should PingAI monitor?") : tr("What would you like to test?")}</h2>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) {
            submit(value.trim());
            set("");
          }
        }}
      >
        <textarea
          rows={1}
          aria-label={research ? tr("Research instructions") : tr("Experiment idea")}
          maxLength={1500}
          placeholder={
            research
              ? tr("Describe a recurring research task, a source or a signal…")
              : tr("Describe an idea in your own words…")
          }
          value={value}
          onChange={(e) => set(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <button
          className="primary"
          disabled={!value.trim()}
          aria-label={research ? tr("Preview task") : tr("Explore idea")}
        >
          <ArrowUp />
        </button>
      </form>
      <div className="suggestions">
        <Sparkles size={14} />
        {examples.map((q) => (
          <button key={q} onClick={() => submit(tr(q))}>
            {tr(q)}
          </button>
        ))}
      </div>
    </section>
  );
}

export function Steps({ labels, index }: { labels: string[]; index: number }) {
  const tr = useText();
  return (
    <div className="steps">
      {labels.map((s, i) => (
        <span
          key={s}
          className={i <= index ? "reached" : ""}
          aria-current={i === index ? "step" : undefined}
        >
          {tr(s)}
        </span>
      ))}
    </div>
  );
}
