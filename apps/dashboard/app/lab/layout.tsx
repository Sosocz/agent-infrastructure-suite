import type { Metadata } from "next";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { LabNav } from "./labnav.tsx";
import "./lab.css";

export const metadata: Metadata = { title: { default: "AIS Lab", template: "%s · AIS Lab" }, description: "Experiments, limits and equations behind AIS, with engines you can run." };

export default async function LabLayout({ children }: { children: React.ReactNode }) {
  const { live } = await catalogue();
  return <div className="lab">
    <div className="lab-bar"><LabNav />
      <span className={`lab-state ${live ? "on" : ""}`} title={live ? "Pages and engines are read from the local service at each request." : "Start research/next/serve.py and set AIS_LAB_URL to run engines."}>
        <i aria-hidden="true" />{live ? "Engines connected" : "Snapshot, engines offline"}</span>
    </div>
    {children}
  </div>;
}
