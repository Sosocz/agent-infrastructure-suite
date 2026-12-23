"use client";

import { useId, useState } from "react";

export type Snippet = { label: string; code: string; title?: string };

/** Tabbed code window with a copy button. Content is plain text: no HTML injection. */
export function CodeTabs({ snippets, foot }: { snippets: Snippet[]; foot?: React.ReactNode }) {
  const [active, setActive] = useState(0);
  const [copied, setCopied] = useState(false);
  const id = useId();
  const current = snippets[active];
  return <div className="codewin">
    <div className="codewin-bar">
      <span className="dots" aria-hidden="true"><i /><i /><i /></span>
      {snippets.length > 1 ? <div className="tabs" role="tablist" aria-label="Language">
        {snippets.map((s, i) => <button key={s.label} role="tab" id={`${id}-t${i}`} aria-controls={`${id}-p`}
          aria-selected={i === active} tabIndex={i === active ? 0 : -1}
          onClick={() => { setActive(i); setCopied(false); }}
          onKeyDown={e => {
            if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
            const next = (active + (e.key === "ArrowRight" ? 1 : snippets.length - 1)) % snippets.length;
            setActive(next); document.getElementById(`${id}-t${next}`)?.focus();
          }}>{s.label}</button>)}
      </div> : <span className="title">{current.title ?? current.label}</span>}
      <button className="copy" onClick={async () => {
        try { await navigator.clipboard.writeText(current.code); setCopied(true); } catch { setCopied(false); }
      }}>{copied ? "Copied" : "Copy code"}</button>
    </div>
    <pre id={`${id}-p`} role="tabpanel" aria-labelledby={`${id}-t${active}`} tabIndex={0}><code>{current.code}</code></pre>
    {foot ? <div className="codewin-foot">{foot}</div> : null}
  </div>;
}
