import test from "node:test";
import assert from "node:assert/strict";
import {Client} from "../dist/index.js";

test("revalidation sends only the encoded bytes",async t=>{
  const c=new Client("https://example.org","ais_example");
  t.mock.method(globalThis,"fetch",async (_,options)=>Response.json(JSON.parse(options.body)));
  const args={current:{},authorized:["a"]};
  assert.deepEqual(await c.transfers.revalidate("t",args),{...args,external:[],content_b64:{}});
  assert.deepEqual(await c.transfers.revalidate("t",{...args,contents:{a:Uint8Array.of(0,255)}}),
    {...args,external:[],content_b64:{a:"AP8="}});
});
