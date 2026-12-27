import { useText } from "../shared/language";
import { Sheet } from "./panels";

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
