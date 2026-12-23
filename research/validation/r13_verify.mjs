// Runs the TypeScript offline verifier on adversarial cases read from stdin. Prints one verdict per case.
import { readFileSync } from "node:fs";
import { verifyCertificateOffline } from "../../sdk/typescript/src/verify.ts";

const cases = JSON.parse(readFileSync(0, "utf8"));
const out = {};
for (const [name, c] of Object.entries(cases)) {
  try {
    const r = await verifyCertificateOffline(c.doc, c.trust, c.expected);
    out[name] = `ok:${r.key_state}:${r.current_validity}`;
  } catch {
    out[name] = "refused";
  }
}
process.stdout.write(JSON.stringify(out));
