import test from "node:test";
import assert from "node:assert/strict";
import {Client, AccountClient, APIError} from "../dist/index.js";

test("Audit scopes Pulse and Recheck requests",async t=>{
  const c=new Client("https://example.org","test-key");
  const paths=[];
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    paths.push(options.method+" "+url.split("/v1/audit/")[1]);
    return Response.json({ok:true});
  });
  await c.pulse.registerSession({});
  await c.pulse.recordVerifiedOutcome("a",{});
  await c.pulse.capabilityHistory("a",2);
  await c.pulse.capabilityStatus("a");
  await c.pulse.compareSessions("a","b");
  await c.recheck({facts:{},claims:{}});
  assert.throws(()=>c.pulse.capabilityStatus("../bad"));
  assert.deepEqual(paths,["POST pulse/sessions","POST pulse/a/observe","GET pulse/a/history?after=2",
    "GET pulse/a/status","GET pulse/a/compare/b","POST recheck"]);
});

test("T75 routes Verify-bound Pulse reads and Signal",async t=>{
  const c=new Client("https://example.org","test-key");
  const calls=[];
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    calls.push(options.method+" "+url.split("/v1/audit/")[1]+(options.body?" "+options.body:""));
    return Response.json({ok:true});
  });
  await c.pulse.capabilityStatus("a",42);
  await c.pulse.compareStandardized("a","b");
  await c.signal.registerFeed({request_id:"r",publisher:"p"});
  await c.signal.changes("f");
  await c.signal.changes("f",3,10);
  await c.signal.ack("f",4);
  await c.signal.cursor("f");
  await c.signal.recheck("f",{x:{supports:[["y"]]}},2);
  await c.signal.changeAuthority("f","p","q");
  assert.throws(()=>c.signal.cursor("../bad"));
  assert.deepEqual(calls,["GET pulse/a/status?as_of_us=42","GET pulse/a/standardized/b",
    'POST signal/feeds {"request_id":"r","publisher":"p"}',"GET signal/f/changes",
    "GET signal/f/changes?after=3&limit=10",'POST signal/f/ack {"cursor":4}',"GET signal/f/cursor",
    'POST signal/f/recheck {"claims":{"x":{"supports":[["y"]]}},"at_seq":2}',
    'POST signal/f/authority {"previous":"p","publisher":"q"}']);
});

test("account methods use session authority only until logout",async t=>{
  const account=new AccountClient("https://example.org","ais_sess_test");
  const calls=[];
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    calls.push([options.method,url.split("/v1/")[1],options.headers.Authorization,options.body]);
    return Response.json({ok:true});
  });
  await account.organization("o");
  await account.trust("o");
  await account.changeRole("o","u","viewer");
  await account.removeMember("o","u");
  await account.changePlan("o","free");
  await account.changePassword("old","new");
  await account.logout();
  await account.plans();
  assert.deepEqual(calls.map(c=>c.slice(0,2)),[
    ["GET","orgs/o"],["GET","orgs/o/trust"],["PATCH","orgs/o/members/u"],
    ["DELETE","orgs/o/members/u"],["POST","orgs/o/subscription"],["POST","account/password"],
    ["POST","account/logout"],["GET","plans"]
  ]);
  assert(calls.slice(0,-1).every(c=>c[2]==="Bearer ais_sess_test"));
  assert.equal(calls.at(-1)[2],undefined);
  assert.deepEqual(JSON.parse(calls[5][3]),{current_password:"old",new_password:"new"});
  assert.throws(()=>account.removeMember("o","../u"));
});

test("reject invalid endpoints, path segments and unsafe amounts",async()=>{
  for(const endpoint of ["http://example.org","https://u:p@example.org","file:///tmp"])
    assert.throws(()=>new Client(endpoint,"example"));
  const c=new Client("https://example.org","example");
  assert.throws(()=>c.missing("../events"));
  await assert.rejects(c.budget("job",Number.MAX_SAFE_INTEGER+1),RangeError);
  assert(!JSON.stringify(c).includes("example"));
});
test("submit with an explicit role and stable event ID",async t=>{
  const c=new Client("https://example.org/proxy/","example");
  const event={event_id:"e",job_id:"j",data:{review:true}};
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    assert.equal(url,"https://example.org/proxy/v1/events");
    assert.equal(options.headers["X-API-Key"],"example");
    assert.equal(options.redirect,"manual");
    assert.deepEqual(JSON.parse(options.body),event);
    return Response.json({duplicate:true});
  });
  assert.equal((await c.record(event)).duplicate,true);
});
test("do not echo server payloads or round unsafe integers",async t=>{
  const c=new Client("https://example.org","example");
  const mock=t.mock.method(globalThis,"fetch",async()=>new Response("sensitive",{status:403}));
  await assert.rejects(c.listJobs(),e=>e instanceof APIError && e.status===403 && !e.message.includes("sensitive"));
  mock.mock.mockImplementation(async()=>new Response('{"total_micros":9007199254740993}'));
  await assert.rejects(c.costs("j"),RangeError);
});

test("versioned jobs and verification prices",async t=>{
  const c=new Client("https://example.org","example");
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    if(url.endsWith("/jobs")) assert.deepEqual(JSON.parse(options.body).expected_sources,["a"]);
    else if(url.endsWith("/inspection-plan")) assert.deepEqual(JSON.parse(options.body),{prices:{b:4},available_micros:5});
    else assert.equal(url,"https://example.org/v1/jobs/j/certificate");
    return Response.json({id:"j"});
  });
  const {id}=await c.createJob({b:1},"mission",[],{expected_sources:["a"]});
  await c.inspectionPlan(id,{b:4},5);
  await c.certificate(id);
});
test("product namespaces build safe paths and bodies",async t=>{
  const c=new Client("https://example.org","example");
  const seen=[];
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    seen.push([options.method,url,options.body===undefined?undefined:JSON.parse(options.body)]);
    return Response.json({id:"x",items:[],limit:2,offset:0,has_more:false});
  });
  await c.datasets.register(new TextEncoder().encode("abc"),{source:"lab",license:"MIT",personal_data:false});
  await c.knowledge.status("k1","v2");
  await c.failures.list(2);
  await c.audit("job",{unit_cost_micros:5});
  await c.startAudit("job");
  const plan={request_id:"plan",cap_ppm:200000,strata:{new:{mass_ppm:1000000,fresh_target_ppm:100000,cost_micros:4}}};
  await c.auditCampaign.reevaluationPlan(plan);
  await c.auditCampaign.reevaluationResult("x");
  assert.deepEqual(seen,[
    ["POST","https://example.org/v1/datasets/register",{content_b64:"YWJj",source:"lab",license:"MIT",personal_data:false}],
    ["GET","https://example.org/v1/knowledge/k1/status?source_version=v2",undefined],
    ["GET","https://example.org/v1/failures?limit=2&offset=0",undefined],
    ["GET","https://example.org/v1/contracts/job/audit?unit_cost_micros=5",undefined],
    ["POST","https://example.org/v1/contracts/job/audit/start",undefined],
    ["POST","https://example.org/v1/audit/reevaluation-plan",plan],
    ["GET","https://example.org/v1/audit/reevaluation-plan/x",undefined],
  ]);
  assert.throws(()=>c.experiments.compare("../x"));
});
test("account client keeps the session in memory and sends it as a bearer token",async t=>{
  const {AccountClient}=await import("../dist/index.js");
  const a=new AccountClient("https://example.org");
  const auth=[];
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    auth.push(options.headers.Authorization);
    return Response.json(url.endsWith("signup")?{session_token:"ais_sess_abc"}:[]);
  });
  await a.signup("a@example.test","long passphrase","Org");
  await a.apiKeys("org_1");
  assert.deepEqual(auth,[undefined,"Bearer ais_sess_abc"]);
  assert(!JSON.stringify(a).includes("ais_sess_abc"));
  assert.throws(()=>new AccountClient("https://example.org","bad token"));
});
