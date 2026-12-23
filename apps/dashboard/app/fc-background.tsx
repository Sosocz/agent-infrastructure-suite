/*
 * AIS hero background. Written for AIS to match the measured look of the firecrawl.dev hero
 * (101 px cells, continuous rules with intersection nodes, centre dots, two orange sparkles,
 * monospace frame labels, column rules). No Firecrawl code or asset is used.
 */
import "./fc-background.css";

const P = 101;   // 100 px cell + 1 px rule
const W = 1314;  // 1112 px column + one cell on each side
const H = 505;   // five rows

type Cell = [x: number, y: number, w: number, h: number];

const CELLS: Cell[] = (() => {
  const out: Cell[] = [];
  for (const x of [0, W - P]) out.push([x, 0, P, 2 * P], [x, 2 * P, P, P], [x, 3 * P, P, 2 * P]);
  for (const x0 of [P, W - 3 * P]) for (let c = 0; c < 2; c++) for (let r = 0; r < 5; r++) out.push([x0 + c * P, r * P, P, P]);
  for (let x = 3 * P; x < W - 3 * P; x += P) out.push([x, 0, P, P]);
  return out;
})();

const RULES = [...new Set(CELLS.flatMap(([x, y, w, h]) => [
  `M${x + .5} ${y + .5}H${x + w + .5}`, `M${x + .5} ${y + h + .5}H${x + w + .5}`,
  `M${x + .5} ${y + .5}V${y + h + .5}`, `M${x + w + .5} ${y + .5}V${y + h + .5}`,
]))].join("");
const NODES = [...new Set(CELLS.flatMap(([x, y, w, h]) => [`${x},${y}`, `${x + w},${y}`, `${x},${y + h}`, `${x + w},${y + h}`]))]
  .map(p => p.split(",").map(Number) as [number, number]);
/** Small blocks of flickering squares: column, row, pattern. */
const BLOCKS: [number, number, string[]][] = [
  [1, 1, ["#"]], [2, 3, ["##.", "#.#", ".##"]], [4, 0, ["#"]], [1, 4, ["##", "##"]],
  [11, 1, [".#.", "###", "#.#"]], [10, 3, ["##", "##"]], [11, 3, ["###", "#.#", "###"]], [8, 0, ["#"]],
];
const SQUARES = BLOCKS.flatMap(([c, r, rows], i) => rows.flatMap((row, y) => [...row].flatMap((mark, x) => mark === "#" ? [{
  x: c * P + P / 2 + (x - (row.length - 1) / 2) * 18, y: r * P + P / 2 + (y - (rows.length - 1) / 2) * 18,
  delay: i * .9 + ((x * 7 + y * 3) % 5) * .22 }] : [])));

/** Character relief behind the hero, computed: high at both sides, flat in the middle. */
const COLS = 116, LINES = 14, INK = " .:-=+*#";
const RELIEF = Array.from({ length: LINES }, (_, line) => Array.from({ length: COLS }, (_, col) => {
  const u = Math.abs(col - (COLS - 1) / 2) / (COLS / 2);
  const crest = 1.5 + 11 * Math.max(0, u - .2) ** 1.5 + 1.3 * Math.sin(u * 19) + .8 * Math.sin(u * 43 + 1);
  const depth = crest - (LINES - 1 - line);
  return INK[Math.max(0, Math.min(INK.length - 1, Math.floor(depth * .9 + ((col * 13 + line * 7) % 3) * .3)))];
}).join(""));
const STARS = [[3 * P, P], [W - 3 * P, P]];
const SPARKLE = "M0 -11C.7 -2 2 -.7 11 0C2 .7 .7 2 0 11C-.7 2 -2 .7 -11 0C-2 -.7 -.7 -2 0 -11Z";

export function FcBackground({ labels = ["[ 200 OK ]", "[ .JSON ]", "[ VERIFY ]", "[ PROOF ]"], hero = false }: { labels?: string[]; hero?: boolean }) {
  return <div className={hero ? "fcb hero" : "fcb"} aria-hidden="true">
    <div className="fcb-rule-y" />
    <div className="fcb-frame">
      <svg className="fcb-grid" width={W} height={H + 1} viewBox={`0 0 ${W} ${H + 1}`}>
        <path className="fcb-cell" d={RULES} />
        {NODES.map(([x, y]) => <circle key={`n${x}-${y}`} cx={x + .5} cy={y + .5} r="2.5" className="fcb-node" />)}
        {CELLS.map(([x, y, w, h]) => <rect key={`d${x}-${y}`} x={x + w / 2 - 1} y={y + h / 2 - 1} width="2" height="2" className="fcb-dot" />)}
        {SQUARES.map(s => <rect key={`f${s.x}-${s.y}`} x={s.x - 5} y={s.y - 5} width="10" height="10" className="fcb-flicker" style={{ animationDelay: `${s.delay}s` }} />)}
        {hero ? <path className="fcb-cell" d={`M.5 -100V0M${P + .5} -100V0M${W - P + .5} -100V0M${W + .5} -100V0`} /> : null}
        {hero ? RELIEF.map((line, i) => <text key={i} className="fcb-relief" x={3 * P + 5} y={H - 6 - (LINES - 1 - i) * 12} textLength={W - 6 * P - 10} xmlSpace="preserve">{line}</text>) : null}
        {STARS.map(([x, y]) => <g key={x} transform={`translate(${x! + .5} ${y! + .5})`}><circle r="22" className="fcb-ring" /><path d={SPARKLE} className="fcb-star" /></g>)}
        {([[P / 2, 23], [P / 2, H - 14], [W - P / 2, 23], [W - P / 2, H - 14]] as const).map(([x, y], i) =>
          <text key={i} x={x} y={y} textAnchor="middle" className="fcb-label">{labels[i]}</text>)}
      </svg>
    </div>
  </div>;
}

/** The two rules that follow the 1112 px column down the whole page. */
export function FcColumnRules() {
  return <div className="fcb-column" aria-hidden="true" />;
}
