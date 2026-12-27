import { research } from "../api/research";
import {
  address,
  agentName,
  agentId,
  reviewAgent,
  sameAddress,
  validTime,
  WalletError,
} from "./browser-wallet";

export type AgentStatus = {
  id: string | null;
  available: boolean;
  manual: boolean;
  state: "disabled" | "pending" | "unknown" | "active" | "revoked";
  address: string | null;
  agentAddress: string | null;
  agentName: string | null;
  expiresAt: string | null;
};

function checkedStatus(result: AgentStatus, owner: string) {
  if (
    !result ||
    (result.id !== null && !agentId(result.id)) ||
    typeof result.available !== "boolean" ||
    typeof result.manual !== "boolean" ||
    !["disabled", "pending", "unknown", "active", "revoked"].includes(result.state) ||
    (result.agentAddress !== null && !address(result.agentAddress)) ||
    (result.agentName !== null && !agentName(result.agentName)) ||
    (result.expiresAt !== null && !validTime(result.expiresAt))
  )
    throw new WalletError("invalid");
  if (result.address !== null && !sameAddress(result.address, owner))
    throw new WalletError("account");
  if (
    ["active", "pending", "unknown"].includes(result.state) &&
    (!result.id || !result.address || !result.agentAddress || !result.agentName)
  )
    throw new WalletError("invalid");
  return result;
}

export async function bindAddress(value: string | null) {
  if (value !== null && !address(value)) throw new WalletError("account");
  return research("wallet", "POST", { address: value });
}
const path = "wallet/agent";
export async function readAgent(owner: string) {
  return checkedStatus(await research<AgentStatus>(path), owner);
}
export async function prepareAgent(owner: string) {
  return reviewAgent(await research(path + "/prepare", "POST", { address: owner }), owner);
}
export async function confirmAgent(owner: string, body: { id: string; signature: string }) {
  const result = checkedStatus(await research<AgentStatus>(path + "/confirm", "POST", body), owner);
  if (result.id !== body.id) throw new WalletError("invalid");
  return result;
}
export async function disableAgent(owner: string, id: string | null | undefined) {
  if (!agentId(id)) throw new WalletError("invalid");
  const result = checkedStatus(
    await research<AgentStatus>(path + "/disable", "POST", { id }),
    owner,
  );
  if (result.id !== id) throw new WalletError("invalid");
  return result;
}
