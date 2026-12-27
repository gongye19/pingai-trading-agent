import type { Studio, Trial } from "../local/studio";

// What a hash route points at. Unknown strategy and deployment links show "missing"
// instead of silently falling back to Home.
export function routeView(
  route: string,
  data: Pick<Studio, "strategies" | "deployments" | "trials">,
  draft: Trial | undefined,
  page?: string,
) {
  const [section, ref, action] = route.split("/");
  const current = data.strategies.find((s) => "strategy/" + s.id === route);
  const deployment =
    section === "deployment"
      ? data.deployments.find((d) => (d.previewId ?? d.paperId) === ref)
      : undefined;
  const trial =
    section === "experiment"
      ? ref === "new"
        ? draft
        : data.trials.find((t) => t.id === ref)
      : undefined;
  const view = current
    ? "detail"
    : deployment
      ? "deployment"
      : section === "experiment"
        ? "experiment"
        : section === "strategy" || section === "deployment"
          ? "missing"
          : route === "experiments" || route === "ideas"
            ? route
            : (page ?? "overview");
  // Experiments opened from the board return there; others return to the list.
  const returnTo: "experiments" | "strategies" =
    section === "experiment" && !["board", "publish"].includes(action) ? "experiments" : "strategies";
  return { ref, current, deployment, trial, view, returnTo };
}
