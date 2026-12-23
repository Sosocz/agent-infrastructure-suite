import assert from "node:assert/strict";
import test from "node:test";
import {prepareLatentTransfer, retrieveLatentCandidate} from "../dist/index.js";

test("paired-anchor signatures match the Python receipt and quantize ties to even", async () => {
  const key = "relative-cosine-v1/ties";
  const args = await prepareLatentTransfer([1,1,1,1], [[1,0,0,0],[-1,0,0,0]], "ties", {retain:true});
  assert.equal(args.content_b64[key], "vz8=");
  assert.equal(args.manifest.artifacts[key], "0b7147ca0a85ce640d3c1440cb71fa9c1b2ca011b38c10252cf238b43e911256");
  const axes = [[1,0],[-1,0]];
  const candidates = [[-1,0],[1,1],[1,1]];
  for (const packet of [args, {manifest:args.manifest}])
    assert.equal(await retrieveLatentCandidate(packet, candidates, axes, "ties"), 1);
  args.content_b64[key] = "AAAA";
  await assert.rejects(retrieveLatentCandidate(args, candidates, axes, "ties"));
});
