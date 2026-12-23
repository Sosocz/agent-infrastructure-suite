// Synthetic fixture only. Deploy the independent observer separately.
import {createHash} from "node:crypto";
import {Client} from "../dist/index.js";

const [manager,agent,observer] = ["MANAGER","AGENT","OBSERVER"].map(
  role=>new Client(process.env.AIS_API_URL,process.env["AIS_"+role+"_KEY"])
);
const names=Array.from({length:100},(_,i)=>"invoice-"+String(i).padStart(3,"0"));
const {id:job}=await manager.createJob(Object.fromEntries(names.map(name=>[name,1])),"100 factures");
await manager.createContract(job,{minimum_coverage:"1",maximum_cost_micros:34200000});
await manager.budget(job,34000000);
const claims=names.map(item=>({item,status:"success"}));
await agent.record({job_id:job,event_id:job+"-claim",data:{items:claims}});
const items=claims.slice(0,90).map(c=>({...c,sha256:createHash("sha256").update(c.item).digest("hex")}));
const charges=[12500000,4200000,2400000,5100000,10000000].map((amount_micros,i)=>({
  charge_id:String(i),amount_micros,category:["model","tool","infra","model","human"][i],
  attempt:String(i%3),outcome:i===3?"failed":"success",model:i<3?"m1":"m2",basis:"billed"
}));
const batch={job_id:job,event_id:job+"-observed",data:{items,charges}};
await observer.record(batch);
const closed=await manager.closeJob(job);
console.log(JSON.stringify({
  overclaimed:(await manager.discrepancies(job)).overclaimed_items.length,claimed:closed.claimed,validated:(await manager.coverage(job)).validated,
  missing:(await manager.missing(job)).items,violations:(await manager.violations(job)).violations,
  valid:(await manager.validate(job)).valid,total_micros:(await manager.costs(job)).total_micros,
  duplicate:(await observer.record(batch)).duplicate,replay:(await manager.replay(job)).matches
}));
