import { headers } from "next/headers";
import { railwayResearch } from "../lib/api/gateway";
import { checkApi } from "../lib/api/status";
import { Workspace } from "../components/workspace/workspace";

export const dynamic = "force-dynamic";
export default async function Home() {
  return <Workspace {...await checkApi(await headers())} researchOnly={railwayResearch()} />;
}
