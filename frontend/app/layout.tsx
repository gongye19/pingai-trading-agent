import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/inter";
import "./style.css";
import "../components/workspace/workspace.css";
import "../components/workspace/studio.css";
import "../components/overview/home.css";
import "../components/chat/assistant.css";
import "../components/strategies/board.css";
import "../components/chat/chat.css";
import "../components/knowledge/notebook.css";
import "../components/accounts/accounts.css";
import "../components/workspace/settings.css";
import "../components/signals/signals.css";
import "../components/operations/operations.css";
import "../components/workspace/workbench.css";

export const metadata: Metadata = {
  title: "PingAI · Investment workspace",
  icons: { icon: "data:," },
  description: "Explore ideas, model trading rules and track simulated results.",
};
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
