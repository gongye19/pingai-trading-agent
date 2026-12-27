import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/inter";
import "./style.css";
import "./workspace.css";
import "./studio.css";
import "./home.css";
import "./assistant.css";
import "./board.css";
import "./chat.css";
import "./notebook.css";
import "./accounts.css";
import "./settings.css";
import "./signals.css";
import "./operations.css";
import "./workbench.css";

export const metadata: Metadata = {
  title: "PingAI · Investment workspace",
  description: "Explore ideas, model trading rules and track simulated results.",
};
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
