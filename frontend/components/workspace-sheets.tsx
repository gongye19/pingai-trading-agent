import { ArrowRight, Check, Plus } from "lucide-react";
import { assets, info, marketOf, money, symbols, type Asset, type Market } from "../lib/demo";
import { Coin } from "./art";
import { useText } from "./language";
import { Sheet } from "./panels";

export function AssetSheet({
  asset,
  close,
  track,
  explore,
}: {
  asset: Asset;
  close: () => void;
  track: () => void;
  explore: (idea: string) => void;
}) {
  const tr = useText();
  const data = info(asset);
  return (
    <Sheet title={data.name} close={close}>
      <div className="sheet-body stack">
        <div className="entity">
          <Coin asset={asset} size={46} />
          <h1>{money(data.price)}</h1>
          <b className={data.move < 0 ? "neg" : "pos"}>{data.move}%</b>
        </div>
        <small>
          {asset} {tr("· Sample price and change since day open")}
        </small>
        <button className="secondary" onClick={track}>
          {tr("Track a signal")} <ArrowRight />
        </button>
        <button
          className="primary"
          onClick={() => explore(tr("Buy " + asset + " when it drops 3%", asset + " 下跌 3% 就买入"))}
        >
          {tr("Test a")} {asset} {tr("idea")} <Plus />
        </button>
      </div>
    </Sheet>
  );
}

export function WatchSheet({
  watch,
  markets,
  toggle,
  close,
}: {
  watch: Asset[];
  // Limit choices to these markets on Home; every symbol elsewhere.
  markets?: Market[];
  toggle: (symbol: Asset, remove: boolean) => void;
  close: () => void;
}) {
  const tr = useText();
  return (
    <Sheet title={tr("Edit watchlist")} close={close} center>
      <div className="sheet-body stack">
        <p>{tr("Select assets to show on your overview.", "选择要在首页自选列表中展示的标的。")}</p>
        {symbols
          .filter((s) => !markets || markets.includes(marketOf(s)))
          .map((s) => (
            <button
              className="line pick"
              key={s}
              data-watch={s}
              aria-pressed={watch.includes(s)}
              onClick={() => toggle(s, watch.includes(s))}
            >
              <span className="entity">
                <Coin asset={s} size={27} />
                {info(s).name}
              </span>
              {watch.includes(s) && <Check />}
            </button>
          ))}
        <button data-watch-done className="primary" onClick={close}>
          {tr("Done")}
        </button>
      </div>
    </Sheet>
  );
}

export function NoteSheet({
  close,
  save,
}: {
  close: () => void;
  save: (text: string, title?: string) => void;
}) {
  const tr = useText();
  return (
    <Sheet title={tr("New note")} close={close} center>
      <form
        className="sheet-body stack"
        onSubmit={(e) => {
          e.preventDefault();
          const fields = new FormData(e.currentTarget);
          const text = String(fields.get("body")).trim();
          if (text) save(text, String(fields.get("title")).trim() || undefined);
        }}
      >
        <input
          name="title"
          maxLength={100}
          aria-label={tr("Title", "标题")}
          placeholder={tr("Title (optional)", "标题（选填）")}
        />
        <textarea
          name="body"
          aria-label={tr("Note text")}
          rows={7}
          autoFocus
          required
          maxLength={50000}
          placeholder={tr("Capture a thought or an assumption…")}
        />
        <div className="actions">
          <button className="primary">{tr("Save note")}</button>
        </div>
      </form>
    </Sheet>
  );
}

// Delete note and reset demo: a question, Cancel and one confirming action.
export function ConfirmSheet({
  title,
  body,
  action,
  confirm,
  close,
}: {
  title: string;
  body?: string;
  action: string;
  confirm: () => void;
  close: () => void;
}) {
  const tr = useText();
  const buttons = (
    <>
      <button className="secondary" onClick={close}>
        {tr("Cancel")}
      </button>
      <button className="primary" onClick={confirm}>
        {action}
      </button>
    </>
  );
  return (
    <Sheet title={title} close={close} center>
      {body ? (
        <div className="sheet-body stack">
          <p>{body}</p>
          <div className="actions">{buttons}</div>
        </div>
      ) : (
        <div className="sheet-body actions">{buttons}</div>
      )}
    </Sheet>
  );
}
