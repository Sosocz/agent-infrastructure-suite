import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { verifyCertificateOffline } from "../src/verify.ts";

const {doc,trust,expected}=JSON.parse(readFileSync(0,"utf8"));
const result=await verifyCertificateOffline(doc,trust,expected);
assert.equal(result.current_validity,"unknown");
assert.equal(result.signature_valid,true);
const bad={...doc,payload:btoa(atob(doc.payload)+" ")};
await assert.rejects(verifyCertificateOffline(bad,trust,expected));
await assert.rejects(verifyCertificateOffline(doc,trust,{...expected,job_id:"other"}));
await assert.rejects(verifyCertificateOffline(doc,trust,{...expected,scope:null}));
await assert.rejects(verifyCertificateOffline(doc,{keys:[]},expected));
const revoked=await verifyCertificateOffline(doc,{keys:[{...trust.keys[0],state:"revoked"}]},expected);
assert.equal(revoked.current_validity,"revoked");
process.stdout.write(JSON.stringify(result));
