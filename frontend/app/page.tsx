import { headers } from "next/headers";
import { Entry } from "../components/landing/entry";
import { railwayResearch } from "../lib/api/gateway";

export default async function Home() {
  const language = (await headers()).get("accept-language") ?? "";
  return <Entry chinese={/^zh/i.test(language)} researchOnly={railwayResearch()} />;
}
