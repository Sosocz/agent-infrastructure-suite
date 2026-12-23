import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
import { Autonomy } from "../dist/index.js";

test("redemption binds the payload before invoking the local effect", async () => {
  const action = Uint8Array.of(1, 2);
  const digest = createHash("sha256").update(action).digest("hex");
  let state = "redeemed";
  const autonomy = new Autonomy(async (method, path, body) => {
    assert.equal(method, "POST");
    assert.equal(path, "audit/autonomy/l/permits/p/redeem");
    assert.equal(body.action_sha256, digest);
    return {id:"p", state, action_sha256:digest};
  });
  const execution = autonomy.execute("l","p",action,bytes=>Array.from(bytes));
  action[0] = 9;
  assert.deepEqual(await execution,[1,2]);
  state = "authorized";
  await assert.rejects(autonomy.execute("l","p",Uint8Array.of(1,2),()=>assert.fail()), /invalid redemption/);
});
