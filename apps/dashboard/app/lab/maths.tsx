import type { Equation } from "@/lib/lab/math.ts";

/** MathML written in this repository when there is one, else the text given by the engine. Text is never read as HTML. */
export function Maths({ equations, text }: { equations?: Equation[]; text: string }) {
  if (!equations) return <p className="equation text">{text}</p>;
  return <>{equations.map(e => <figure key={e.say} className="equation" tabIndex={0}>
    <div dangerouslySetInnerHTML={{ __html: `<math display="block">${e.mathml}</math>` }} />
    <figcaption>{e.say}</figcaption>
  </figure>)}</>;
}
