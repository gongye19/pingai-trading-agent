import { Entry } from "../components/landing/entry";
import { railwayResearch } from "../lib/api/gateway";

export const dynamic = "force-dynamic";

export default function Home() {
  return <Entry researchOnly={railwayResearch()} />;
}
