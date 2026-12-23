import type { ReactNode } from "react";

/** A full-width section of the column, opened by a numbered rule like "[ 02 / 08 ] · PRODUCTS". */
export function Band({ n, of, label, children, className = "", id }: {
  n?: number; of?: number; label?: string; children: ReactNode; className?: string; id?: string;
}) {
  const pad = (v: number) => String(v).padStart(2, "0");
  return <section id={id} className={`band ${className}`}>
    {label ? <span className="band-label" aria-hidden="true">{n !== undefined && of !== undefined ? <><b>[ {pad(n)} / {pad(of)} ]</b> · </> : null}{label}</span> : null}
    {children}
  </section>;
}

export function Levels({ value, max = 8 }: { value: number; max?: number }) {
  return <span className="levels" role="img" aria-label={`Level ${value} of ${max}`}>
    {Array.from({ length: max }, (_, i) => <i key={i} className={i < value ? "on" : undefined} />)}
  </span>;
}

export function PageHead({ eyebrow, title, lead, children }: { eyebrow?: string; title: ReactNode; lead?: ReactNode; children?: ReactNode }) {
  return <header className="page-head">
    {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
    <h1>{title}</h1>
    {lead ? <p className="lead">{lead}</p> : null}
    {children}
  </header>;
}
