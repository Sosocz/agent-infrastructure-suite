// Use the real server action, HTTP client, API and database. Only supply the Next request context.
import assert from "node:assert/strict";
import {registerHooks} from "node:module";
import {randomUUID} from "node:crypto";
import {AccountClient} from "../../sdk/typescript/dist/index.js";

const base = process.env.AIS_API_URL;
assert.match(base, /^http:\/\/127\.0\.0\.1:[0-9]+$/);
const modules = new Map([
  ["server-only", ""],
  ["next/headers", "export const cookies = async () => globalThis.jar; export const headers = async () => new Headers()"],
  ["next/navigation", "export const redirect = path => { throw new Error(path) }"],
  ["next/cache", "export const revalidatePath = () => {}"],
]);
registerHooks({
  resolve(spec, context, next) {
    if (modules.has(spec)) {
      return {url: "data:text/javascript," + encodeURIComponent(modules.get(spec)), shortCircuit: true};
    }
    if (spec === "@/lib/api.ts") {
      return {url: new URL("../../apps/dashboard/lib/api.ts", import.meta.url).href, shortCircuit: true};
    }
    return next(spec, context);
  },
});
const {createMission} = await import("../../apps/dashboard/app/actions.ts");
const {call} = await import("../../apps/dashboard/lib/api.ts");
const owner = new AccountClient(base);
const guest = new AccountClient(base);
async function signup(client) {
  const email = randomUUID() + "@example.test";
  const data = await client.signup(email, randomUUID(), "Console");
  await client.verifyEmail(data.email_verification.token);
  return data;
}
const a = await signup(owner);
const b = await signup(guest);
const org = a.organization.id;
const useSession = person => {
  globalThis.jar = new Map([
    ["ais_org", {value: org}],
    ["ais_session", {value: person.session_token}],
  ]);
};
const submit = extra => {
  const form = new FormData();
  const values = {items:"a\nb\nc", critical:"c", mode:"statistical", consent:"on",
    risk_limit:"0.05", minimum_coverage:"0.5", ...extra};
  for (const [k,v] of Object.entries(values)) form.set(k,v);
  return createMission(undefined, form);
};
const read = async path => {
  const result = await call("GET", path, {mode:"console"});
  assert.equal(result.ok, true);
  return result.data;
};
try {
  const invite = await owner.invite(org, b.user.email, "viewer");
  await guest.acceptInvitation(invite.invitation.token);
  useSession(b);
  assert.ok((await submit({})).error);
  useSession(a);
  for (const invalid of [{consent:""}, {risk_limit:""}, {mode:"unknown"}, {deadline_hours:"8761"},
    {items:"a,1,2\nb\nc"}, {risk_limit:"0.21"}, {items:"a,1\nb,2\nc"}]) {
    assert.ok((await submit(invalid)).error);
  }
  assert.deepEqual(await read("jobs"), []);
  for (const mode of ["exhaustive", "statistical"]) {
    await assert.rejects(submit({mode, deadline_hours:"8760"}), /^Error: \/app\/missions\/[A-Za-z0-9_-]+$/);
  }
  const jobs = await read("jobs");
  assert.equal(jobs.length, 2);
  const reports = await Promise.all(jobs.map(job => read("contracts/"+job.id+"/report")));
  const audits = reports.filter(r => r.certification).map(r => r.certification);
  assert.equal(audits.length, 1);
  assert.equal(audits[0].state, "not_started");
  assert.equal(audits[0].risk_limit, "0.05");
  assert.equal(audits[0].population, 2);
} finally {
  await owner.logout();
  await guest.logout();
}
