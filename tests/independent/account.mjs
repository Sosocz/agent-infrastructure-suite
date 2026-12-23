import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AccountClient } from "../../sdk/typescript/dist/index.js";

const {url, email, password, replacement, org, user, registry} =
  JSON.parse(readFileSync(0, "utf8"));
const owner = new AccountClient(url);
await owner.login(email, password);
try {
  assert.deepEqual(await owner.trust(org), registry);
  assert.deepEqual(await owner.changeRole(org, user, "developer"), {user_id: user, role: "developer"});
  const changed = (await owner.members(org)).find(m => m.user_id === user);
  assert.equal(changed.role, "developer");
  assert.deepEqual(await owner.removeMember(org, user), {removed: user});
  assert.deepEqual(await owner.changePlan(org, "free"), {organization: org, previous: "free", plan: "free"});
  await owner.changePassword(password, replacement);
  assert.deepEqual(await owner.trust(org), registry);
} finally {
  await owner.logout();
}
