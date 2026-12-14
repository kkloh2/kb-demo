import { kbMembersPath, type KbDetail as Kb } from "../../api/knowledgeBases";
import { UsersPanel } from "../../components/UsersPanel";

/** Users & Groups of a knowledge base (owners and platform administrators). */
export function UsersTab({ token, kb, onSessionEnded }: { token: string; kb: Kb; onSessionEnded: (m: string) => void }) {
  return <UsersPanel token={token} path={kbMembersPath(kb.id)} what="knowledge base" onSessionEnded={onSessionEnded} />;
}
