/** Offline verification of AIS certificates: v1/v3 (exhaustive) and v2/v4/v5 (statistical, R15).
 * Single-signature DSSE profile. No network or private key. */
import type { Scope, ObservedScope, Ratio } from "./index.js";

const media = "application/vnd.ais.mission-certificate.v1+json";
const mediaV2 = "application/vnd.ais.mission-certificate.v2+json";
const profiles=[media,mediaV2,"application/vnd.ais.mission-certificate.v3+json","application/vnd.ais.mission-certificate.v4+json","application/vnd.ais.mission-certificate.v5+json"];
export interface Envelope {
  payloadType: string; payload:string; signatures:{keyid:string; sig:string}[];
}
export interface TrustRegistry {
  keys:{organization:string; public_key:string; state:"active"|"retired"|"revoked"}[];
}
export interface Expected {organization:string; job_id:string; scope:Scope|ObservedScope|null}
export interface SignedClaims extends Expected {
  schema_version:string; key_id:string; policy:string; rules_version:string;
  issued_at:string; closed_at:string; snapshot_digest:string; contract_digest:string;
  manifest_digest:string; evidence_digest:string; event_count:string; journal_offset:string|null;
  decision:"accept"|"reject"|"pending"; checks:Record<string,boolean|null>;
  rules:Record<string,string|boolean|null>; coverage_lower:Ratio; coverage_upper:Ratio;
  cost_lower_micros:string; cost_upper_micros:string|null; ledger_complete:boolean;
  /** Present in v2, v4 and v5: coverage certified by a sample audit, with a risk limit. Never exhaustive. */
  guarantee?:Guarantee;
}
export interface Guarantee {
  kind:"statistical"; method:"ppr_confidence_sequence"|"stratified_ppr_v1"; risk_limit:string;
  strata?:{name:string; population:string; tolerance:string; checked:string; defects:string; risk_limit:string}[]; prior_a:string;
  prior_b:string; population:string; tolerance:string; checked:string; defects:string;
  state:"certified"|"proved"|"refuted"|"continue"|"not_started"; seed_digest:string|null;
}
export interface Verification {
  signature_valid:true; claims:SignedClaims; key_state:"active"|"retired"|"revoked";
  current_validity:"unknown"|"revoked"|"current"|"inconsistent";
}
function product(first:number,count:number):bigint {
  if(count<=32) {
    let v=1n;
    for(let i=0;i<count;i++) v*=BigInt(first+i);
    return v;
  }
  const left=Math.floor(count/2);
  return product(first,left)*product(first+left,count-left);
}
function ratio(value:string):[bigint,bigint] {
  const [whole,exponent="0"]=value.split("E-");
  const [integer,fraction=""]=whole.split(".");
  return [BigInt(integer+fraction),10n**BigInt(fraction.length+Number(exponent))];
}
function auditVerdict(g:Guarantee,minimum:unknown,group=false):Guarantee["state"] {
  requireValid(typeof minimum==="string" && /^(?:0\.[0-9]{1,9}|[1-9][0-9]?(?:\.[0-9]{1,2})?E-[789])$/.test(minimum));
  const [n,m,t,k,a,b]=[g.population,g.tolerance,g.checked,g.defects,g.prior_a,g.prior_b].map(Number);
  const [r,s]=ratio(g.risk_limit), [p,q]=ratio(minimum);
  requireValid(n>=1 && n<=100000 && m<n && k<=t && t<=n && a>=1 && a<=1000000 && b>=1 && b<=1000000
    && r>0n && r*5n<=s && p>0n && p<q && (group || BigInt(m)===BigInt(n)-(BigInt(n)*p+q-1n)/q));
  if(g.strata!==undefined) {
    requireValid(Array.isArray(g.strata) && g.strata.length>=1 && g.strata.length<=128 && isHex(g.seed_digest));
    const names = new Set<string>();
    const states = new Set<Guarantee["state"]>();
    let population=0, checked=0, defects=0, tolerance=0, risk=0n;
    for(const entry of g.strata) {
      requireValid(exactKeys(entry,["name","population","tolerance","checked","defects","risk_limit"])
        && typeof entry.name==="string" && /^[a-zA-Z0-9._:/-]{1,128}$/.test(entry.name)
        && !names.has(entry.name) && typeof entry.risk_limit==="string"
        && /^0\.[0-9]{1,9}$/.test(entry.risk_limit)
        && [entry.population,entry.tolerance,entry.checked,entry.defects].every(natural));
      names.add(entry.name);
      population+=Number(entry.population);
      checked+=Number(entry.checked);
      defects+=Number(entry.defects);
      tolerance+=Number(entry.tolerance);
      const [num,den]=ratio(entry.risk_limit);
      risk+=num*1000000000n/den;
      requireValid(population<=n && checked<=t && defects<=k && tolerance<=m);
      states.add(auditVerdict({...g,...entry,strata:undefined},minimum,true));
    }
    requireValid(population===n && checked===t && defects===k && risk*s<=r*1000000000n);
    for(const state of ["refuted","continue","certified","proved"] as const) {
      if(states.has(state)) return state;
    }
    throw new Error("Missing strata");
  }
  if(g.seed_digest===null) {requireValid(t===0);return "not_started";}
  if(k>m) return "refuted";
  if(t-k>=n-m) return "proved";
  if(t===0) return "continue";
  const x=Math.min(n-t+k,Math.max(m+1,Math.floor(k*(n+1)/t)));
  const lhs=product(x-k+1,k)*product(n-x-t+k+1,t-k)*product(a+b,t);
  const rhs=product(n-t+1,t)*product(a,k)*product(b,t-k);
  return lhs*s<=rhs*r?"certified":"continue";
}
function requireValid(value:unknown): asserts value {
  if (!value) throw new Error("Invalid or untrusted AIS certificate");
}
function decode(value:string) {
  requireValid(typeof value==="string" && value.length>0 && value.length<=2_000_000);
  const bytes=atob(value);
  requireValid(btoa(bytes)===value);
  return Uint8Array.from(bytes,c=>c.charCodeAt(0));
}
function isHex(value:unknown):value is string {
  return typeof value==="string" && /^[0-9a-f]{64}$/.test(value);
}
function natural(value:unknown) {
  return typeof value==="string" && /^(0|[1-9][0-9]{0,99})$/.test(value);
}
function validRatio(r:Ratio) {
  return natural(r.num) && natural(r.den) && r.den!=="0";
}
// Field order of the signer's serialization (backend/attestations.py, class Claims).
const claimFields=["schema_version","key_id","organization","job_id","scope","policy","rules_version",
  "issued_at","closed_at","contract_digest","manifest_digest","snapshot_digest","evidence_digest",
  "event_count","journal_offset","decision","checks","rules","coverage_lower","coverage_upper",
  "cost_lower_micros","cost_upper_micros","ledger_complete"];
const guaranteeFields=["kind","method","risk_limit","prior_a","prior_b","population","tolerance",
  "checked","defects","state","seed_digest"];
function exactKeys(value:unknown,keys:string[]) {
  return typeof value==="object" && value!==null && !Array.isArray(value) &&
    JSON.stringify(Object.keys(value))===JSON.stringify(keys);
}
function inScope(a:Scope|null,b:Scope|null) {
  if(a===null || b===null) return a===b;
  return Object.keys(a).length===Object.keys(b).length && Object.keys(a).every(k=>{
    const v=a[k as keyof Scope];
    return Object.hasOwn(b,k) && typeof v==="string" && /^[a-zA-Z0-9._:/-]{1,128}$/.test(v) && v===b[k as keyof Scope];
  });
}
const FIELD=2n**255n-19n;
const SMALL_ORDER=new Set([0n,1n,FIELD-1n,
  2707385501144840649318225287225658788936804267575313519463743609750303402022n,
  55188659117513257062467267217118295137698188065244968500265048394206261417927n]);

export async function verifyCertificateOffline(doc:Envelope,registry:TrustRegistry,expected:Expected):Promise<Verification> {
  const version=profiles.indexOf(doc.payloadType)+1;
  const statistical=version===2 || version===4 || version===5;
  requireValid(version>0 && Object.keys(doc).length===3 &&
    Array.isArray(doc.signatures) && doc.signatures.length===1);
  const sig=doc.signatures[0];
  requireValid(isHex(sig.keyid) && Object.keys(sig).length===2 && sig.sig.length===88);
  const raw=decode(doc.payload), signature=decode(sig.sig);
  requireValid(signature.length===64 && registry.keys.length<=4096);
  let selected:TrustRegistry["keys"][number]|undefined;
  let publicBytes:Uint8Array<ArrayBuffer>|undefined;
  for(const key of registry.keys) {
    // Same strictness as the Python registry: every entry is validated, not only this organization's.
    requireValid(exactKeys(key,["organization","public_key","state"]) && isHex(key.public_key) &&
      typeof key.organization==="string" && ["active","retired","revoked"].includes(key.state));
    if(key.organization!==expected.organization) continue;
    const bytes=Uint8Array.from(key.public_key.match(/../g)!,x=>parseInt(x,16));
    const id=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),
      b=>b.toString(16).padStart(2,"0")).join("");
    if(id===sig.keyid) {
      requireValid(!selected);
      selected=key;
      publicBytes=bytes;
    }
  }
  requireValid(selected && publicBytes);
  // Low-order or non-canonical keys: anyone can sign for them. Same refusal as the Python verifier.
  let y=0n;
  for(let i=31;i>=0;i--) y=(y<<8n)|BigInt(i===31?publicBytes[i]!&127:publicBytes[i]!);
  requireValid(y<FIELD && !SMALL_ORDER.has(y));
  const key=await crypto.subtle.importKey("raw",publicBytes,"Ed25519",false,["verify"]);
  // DSSE pre-authentication encoding. The fixed media type is ASCII.
  const type=doc.payloadType;
  const header=new TextEncoder().encode("DSSEv1 "+type.length+" "+type+" "+raw.length+" ");
  const pae=new Uint8Array(header.length+raw.length);
  pae.set(header); pae.set(raw,header.length);
  requireValid(await crypto.subtle.verify("Ed25519",key,signature,pae));
  const body=new TextDecoder("utf-8",{fatal:true}).decode(raw);
  const c:SignedClaims=JSON.parse(body);
  // Only the signer's exact serialization is accepted: rejects duplicate keys (JSON.parse keeps the
  // last one, Python refuses), unknown or missing fields, reordering and whitespace.
  requireValid(exactKeys(c,statistical?[...claimFields,"guarantee"]:claimFields) && JSON.stringify(c)===body);
  const baseScope=["revision","data_version","rule_version"];
  if(version>=3){
    const s=c.scope as ObservedScope;
    requireValid(exactKeys(s,[...baseScope,"observer","separation"]) &&
      /^[a-f0-9]{32}$/.test(s.observer) &&
      ["distinct_member","same_member_explicit","operator_issued","mixed_issuer_explicit"].includes(s.separation));
  } else requireValid(c.scope===null || exactKeys(c.scope,baseScope));
  requireValid(
    exactKeys(c.coverage_lower,["num","den"]) && exactKeys(c.coverage_upper,["num","den"]) &&
    typeof c.issued_at==="string" && typeof c.closed_at==="string" &&
    typeof c.checks==="object" && c.checks!==null && !Array.isArray(c.checks) &&
    typeof c.rules==="object" && c.rules!==null && !Array.isArray(c.rules) &&
    Object.values(c.rules).every(v=>v===null || typeof v==="string" || typeof v==="boolean"));
  requireValid(c.schema_version==="ais.mission-certificate/"+version && c.policy==="3" &&
    c.key_id===sig.keyid && c.organization===expected.organization &&
    c.job_id===expected.job_id && inScope(c.scope,expected.scope));
  requireValid([c.contract_digest,c.manifest_digest,c.snapshot_digest,c.evidence_digest].every(isHex)
    && natural(c.event_count) && (c.journal_offset===null || natural(c.journal_offset))
    && natural(c.cost_lower_micros) && (c.cost_upper_micros===null || natural(c.cost_upper_micros))
    && validRatio(c.coverage_lower) && validRatio(c.coverage_upper)
    && typeof c.ledger_complete==="boolean" && /^missions\/3\+\d+\.\d+\.\d+$/.test(c.rules_version));
  const checks=Object.values(c.checks);
  requireValid(checks.every(v=>v===null || typeof v==="boolean") && c.checks.closed===true
    && c.checks.replay===true && c.checks.not_revoked===true &&
    c.decision===(checks.includes(false)?"reject":checks.includes(null)?"pending":"accept"));
  // The two guarantees never mix: exhaustive coverage check xor sample audit check.
  if(!statistical) requireValid("coverage" in c.checks && !("sample_audit" in c.checks));
  else {
    const g=c.guarantee as Guarantee;
    requireValid(exactKeys(g,version===5?[...guaranteeFields,"strata"]:guaranteeFields) && g.kind==="statistical" &&
      g.method===(version===5?"stratified_ppr_v1":"ppr_confidence_sequence") && typeof g.risk_limit==="string" &&
      /^0\.[0-9]{1,9}$/.test(g.risk_limit) &&
      [g.prior_a,g.prior_b,g.population,g.tolerance,g.checked,g.defects].every(natural) &&
      ["certified","proved","refuted","continue","not_started"].includes(g.state) &&
      (g.seed_digest===null || isHex(g.seed_digest)));
    requireValid(auditVerdict(g,c.rules.minimum_coverage)===g.state);
    const sound=g.state==="certified" || g.state==="proved";
    requireValid(!("coverage" in c.checks) && c.checks.sample_audit===sound &&
      BigInt(g.defects)<=BigInt(g.checked) && BigInt(g.checked)<=BigInt(g.population) &&
      BigInt(g.tolerance)<BigInt(g.population) && (g.seed_digest===null)===(g.state==="not_started"));
  }
  return {signature_valid:true,claims:c,key_state:selected.state,
    current_validity:selected.state==="revoked"?"revoked":"unknown"};
}
