import assert from "node:assert/strict";
import {Client} from "../../sdk/typescript/dist/index.js";

const sdk = new Client(process.env.AIS_API_URL, process.env.AIS_MANAGER_KEY);
const job = await sdk.createMission({items:{first:1},critical:["first"]},{minimum_coverage:"1"});
assert.equal((await sdk.report(job.id)).rules.minimum_coverage,"1");
const bytes = new Uint8Array(65542).fill(255).subarray(1,65540);
bytes[65536] = 0;
const {id} = await sdk.datasets.register(bytes,{source:"local",license:"MIT",personal_data:false});
const proof = await sdk.datasets.fingerprintStream(bytes,1);
assert.equal(proof.bytes,bytes.length);
assert.equal(proof.path.length,1);
const block = bytes.subarray(65536);
assert.equal((await sdk.datasets.verifyBlock(id,block,1,proof.path,1)).matches,true);
block[0] = 1;
assert.equal((await sdk.datasets.verifyBlock(id,block,1,proof.path,1)).matches,false);
console.log("TypeScript dataset inclusion and altered block rejection passed");
