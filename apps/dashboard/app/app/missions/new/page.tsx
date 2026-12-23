import Link from "next/link";

import { CreateMissionForm } from "../../../forms.tsx";

export default function NewMission() {
  return (
    <>
      <p><Link href="/app/missions">← Missions</Link></p>
      <h1>New mission</h1>
      <p className="muted">
        Declare the items and the contract before the agent starts. Then give the agent an <span className="mono">agent</span>{" "}
        key and the checker an <span className="mono">observer</span> key (API keys page).
      </p>
      <div className="panel"><CreateMissionForm /></div>
    </>
  );
}
