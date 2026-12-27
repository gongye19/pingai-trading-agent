import { checkApi } from "../lib/api/status";
import { Workspace } from "../components/workspace/workspace";

export const dynamic = "force-dynamic";
export default async function Home() {
  return <Workspace api={await checkApi()} />;
}
