import { headers } from "next/headers";
import { checkApi } from "../lib/api/status";
import { Workspace } from "../components/workspace/workspace";

export const dynamic = "force-dynamic";
export default async function Home() {
  return <Workspace {...await checkApi(await headers())} />;
}
