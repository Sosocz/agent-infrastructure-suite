import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { verifyCertificateOffline } from "../../sdk/typescript/dist/index.js";
const [doc,trust,expected]=JSON.parse(readFileSync(0,"utf8"));
const result=await verifyCertificateOffline(doc,trust,expected);
assert.deepEqual(result.claims.scope,expected.scope);
for (const changes of [{separation:"operator_issued"},{observer:"invalid"},{extra:"x"}]) {
  const scope={...expected.scope,...changes};
  await assert.rejects(verifyCertificateOffline(doc,trust,{...expected,scope}));
}
