import { useState } from "react";
import { File as FileIcon, Link2, Quote, Upload } from "lucide-react";
import { type Note, id, now } from "../../lib/local/demo";
import { attachment, webLink } from "../../lib/knowledge/notebook";
import { Sheet } from "../workspace/panels";
import { useText } from "../shared/language";

export function ImportSource({
  initial,
  cancel,
  added,
}: {
  initial?: File;
  cancel: () => void;
  added: (note: Note) => void;
}) {
  const tr = useText();
  const [file, setFile] = useState<File | undefined>(initial);
  const [kind, setKind] = useState<"file" | "link" | "clip">("file");
  const [error, warn] = useState(""),
    [busy, setBusy] = useState(false);
  async function importSource(form: HTMLFormElement) {
    const fields = new FormData(form),
      title = String(fields.get("title") ?? "").trim(),
      excerpt = String(fields.get("excerpt") ?? "").trim();
    const url = kind === "link" ? webLink(String(fields.get("url") ?? "")) : undefined;
    if (kind === "link" && !url) {
      warn(
        tr("Enter an http or https URL without credentials.", "请输入不含凭据的 http 或 https 网址。"),
      );
      return;
    }
    if (kind === "file" && !file) {
      warn(tr("Choose a file first.", "请先选择文件。"));
      return;
    }
    if (kind === "clip" && !excerpt) {
      warn(tr("Paste some text first.", "请先粘贴内容。"));
      return;
    }
    const item: Note = {
      id: id(),
      kind,
      title: title || (url && new URL(url).hostname) || file?.name || excerpt.slice(0, 48),
      text: "",
      date: now(),
      url,
      excerpt: excerpt || undefined,
    };
    setBusy(true);
    try {
      if (kind === "file" && file) {
        item.file = { name: file.name, type: file.type, size: file.size };
        if (/\.(txt|md|csv|json|log)$/i.test(file.name))
          item.excerpt = await file.slice(0, 32000).text();
        await attachment(item.id, file);
      }
      added(item);
    } catch {
      warn(
        tr("Could not save the file. Check browser storage.", "保存文件失败，请检查浏览器存储空间。"),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet
      center
      title={tr("Add source", "添加资料")}
      close={() => {
        if (!busy) cancel();
      }}
    >
      <form
        className="sheet-body stack import-form"
        onSubmit={(e) => {
          e.preventDefault();
          void importSource(e.currentTarget);
        }}
      >
        <div className="discover-source">
          <input
            aria-label={tr("Web search", "网络搜索")}
            placeholder={tr("Find new sources on the web", "在网络中搜索新来源")}
            disabled
          />
          <div className="line">
            <span>Web · {tr("Fast research", "快速研究")}</span>
            <small>{tr("Preview only · Offline", "仅预览 · 未联网")}</small>
          </div>
        </div>
        <div className="studio-tabs">
          {(
            [
              ["file", FileIcon, tr("Upload file", "上传文件")],
              ["link", Link2, tr("Website or article", "网站或文章")],
              ["clip", Quote, tr("Paste text", "粘贴文字")],
            ] as const
          ).map(([k, I, t]) => (
            <button
              type="button"
              key={k}
              aria-pressed={kind === k}
              onClick={() => {
                if (kind === k || busy) return;
                setKind(k);
                warn("");
                setFile(undefined);
              }}
            >
              <I />
              {t}
            </button>
          ))}
        </div>
        <label>
          {tr("Title", "标题")}
          <input name="title" maxLength={100} placeholder={tr("Optional", "选填")} />
        </label>
        {kind === "file" ? (
          <label
            className="file-hint"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
            }}
          >
            <Upload />
            {file?.name || tr("Choose a file or drop it here", "选择文件或拖入此处")}
            <input type="file" onChange={(e) => setFile(e.target.files?.[0])} />
          </label>
        ) : kind === "link" ? (
          <label>
            URL
            <input name="url" type="url" required placeholder="https://…" />
          </label>
        ) : (
          <label>
            {tr("Source text", "原文")}
            <textarea rows={6} maxLength={50000} required name="excerpt" />
          </label>
        )}
        <small>
          {tr(
            "Local only. Links are bookmarks. Files are attached, with a text preview for TXT, MD, CSV, JSON and LOG.",
            "仅保存在本机。链接保存为书签，文件保留原件，TXT、MD、CSV、JSON 和 LOG 支持文本预览。",
          )}
        </small>
        {error && <p role="alert">{error}</p>}
        <button className="primary" disabled={busy}>
          {tr("Add source", "添加资料")}
        </button>
      </form>
    </Sheet>
  );
}
