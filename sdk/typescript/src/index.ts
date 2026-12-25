/** Server-side client. Create one instance per authorized role. */
export {prepareLatentTransfer, retrieveLatentCandidate} from "./latent.js";
import type {Envelope, Verification, TrustRegistry} from "./verify.js";
export {verifyCertificateOffline} from "./verify.js";
export type {Envelope, TrustRegistry, Expected, SignedClaims, Guarantee, Verification} from "./verify.js";
export interface Charge {
  charge_id: string; category: "model"|"tool"|"infra"|"storage"|"human"|"other";
  amount_micros: number; currency?: "EUR"; attempt: string; model?: string;
  outcome: "success"|"failed"; basis: "estimated"|"billed";
}
export interface Scope { revision:string; data_version:string; rule_version:string }
export interface Observation {
  scope?: Scope;
  job_id: string; event_id: string; agent_id?: string; timestamp?: string;
  schema_version?: "1.0"; event_type?: "mission.observation";
  data: {items?: {item: string; status: "success"|"skipped"|"failed"|"impossible_for_epoch"; attempt?:string; sha256?: string; format?: string}[];
         charges?: Charge[]; review?: boolean; review_digest?:string; reconciliation?:"final"};
}
export interface Rules {
  minimum_coverage?: string | number; maximum_cost_micros?: number | null;
  output_format?: string | null; deadline_seconds?: number | null; human_review?: boolean;
  /** R15. Fixed with the contract, before the mission starts. Exhaustive by default. */
  certification?: Certification;
}
export interface Certification {
  mode: "exhaustive"|"statistical"; risk_limit?: string; prior?: [number, number];
}
/** Statistical certification state (R15). Never present on exhaustive contracts. */
export interface SampleAudit {
  mode: "statistical"; method: "ppr_confidence_sequence"; risk_limit: string; prior: [number, number];
  population: number; tolerance: number; audit_started: boolean;
  state: "not_started"|"continue"|"certified"|"proved"|"refuted";
  guarantee: "statistical"|"exact"|null; checked: number; defects: number; seed_digest?: string;
}
export interface AuditStatus extends SampleAudit {
  job_id: string; seed?: string; started_at?: string; next_items?: string[];
  plan?: Record<string, unknown>;
}
export interface Report {
  job_id: string; decision?: "accept"|"reject"|"unknown"; valid: boolean; violations: string[]; rules: Rules;
  certification?: SampleAudit;
}
export interface Page<T = Record<string, unknown>> {
  items: {id: string; created_at: string; version: number; summary: T}[];
  limit: number; offset: number; has_more: boolean;
}
type Json = Record<string, unknown>;

type FlowEpoch = {flow: string; epoch: number};
type FlowLease = {lease_us: number; standby: string[]} | {lease_us?: never; standby?: never};
export type FlowOperation =
  | ({op:"spawn"; parent:string; child:string; epoch:number; rights:string[]; budget:number;
      deadline?:string; holder?:string; group?:string; model?:string} & FlowLease)
  | (FlowEpoch & {op:"effect"; key:string; right:string; cost:number; payload_sha256:string})
  | (FlowEpoch & {op:"read_checkpoint"})
  | (FlowEpoch & {op:"suspend"; state_sha256:string; checkpoint_b64?:string; obligations?:string[]; heirs?:string[]})
  | (FlowEpoch & {op:"resume"; continuation_sha256:string; model?:string})
  | (FlowEpoch & {op:"commit"; result_sha256:string})
  | (FlowEpoch & {op:"renew"})
  | {op:"reclaim"; flow:string}
  | (FlowEpoch & {op:"preempt"; via:string; heirs?:string[]})
  | (FlowEpoch & {op:"cancel"; via:string})
  | (FlowEpoch & {op:"revoke"; via:string; rights:string[]});
type Call = <T>(method: "GET"|"POST"|"DELETE", path: string, body?: unknown) => Promise<T>;
export interface Bill {
  cost_lower_micros?:number; cost_upper_micros?:number|null; ledger_complete?:boolean;
  known_charges_settled?:boolean; budget_state?:"pass"|"fail"|"unknown";
  billed_micros: number; estimated_micros: number; failed_micros: number; total_micros: number;
  settled: boolean; by_category: Record<string, number>; by_model: Record<string, number>;
  attempts: number; charges: number;
}
export interface Ratio {num:string; den:string}
export interface Certificate {
  job_id:string; scope:Scope|null; decision:"pending"|"accept"|"reject"; signed:boolean;
  checks:Record<string,boolean|null>; mandatory:string[]; review_digest:string; report:Report;
  ledger:Bill; unresolved:string[]; missing_sources:string[]; rules_version:string;
  coverage:{coverage_lower:Ratio;coverage_upper:Ratio;conflicts:string[];impossible_items:string[]};
}
export interface Receipt {
  coverage_lower?:Ratio; coverage_upper?:Ratio; conflict_count?:number;
  id: string; name: string; status: "open"|"closed"|"complete"|"incomplete";
  created_at: string; closed_at: string|null; validated?: number; expected?: number;
  claimed?: number; overclaimed?:number; contradictions?:number; critical_missing_count?:number; errors?: number; skipped?: number; duplicates?: number;
  formats?: string[]; ratio?: number; weighted_ratio?: number;
  done_weight?: number; total_weight?: number; costs?: Bill; contract?: Report;
}
export interface Replay {
  matches: boolean; rules_version: string; event_count: number; digest: string;
  snapshot_matches?: boolean; decision_matches?: boolean; digest_matches?: boolean;
}
export class APIError extends Error {
  constructor(public readonly status: number, public readonly code: string) {
    super("AIS " + status + ": " + code);
  }
}
function id(value: string) {
  if (typeof value !== "string" || !/^[a-zA-Z0-9_-]{1,128}$/.test(value)) throw TypeError("Invalid resource ID");
  return value;
}
function checked(_key: string, value: unknown) {
  if (typeof value === "number" && (!Number.isFinite(value) ||
      (Number.isInteger(value) && !Number.isSafeInteger(value)))) throw RangeError("Unsafe number");
  return value;
}
function endpoint(url: string) {
  const base = new URL(url);
  const local = ["127.0.0.1","localhost","[::1]"].includes(base.hostname);
  if (base.username || base.password || base.search || base.hash ||
      !(base.protocol === "https:" || (local && base.protocol === "http:"))) {
    throw TypeError("Use HTTPS or a loopback HTTP endpoint");
  }
  return base.href.replace(/\/+$/, "") + "/v1/";
}
async function send<T>(base: string, headers: Record<string,string>, timeout: number,
                       method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(base + path, {
    method, redirect: "manual", signal: AbortSignal.timeout(timeout),
    headers: {...headers, "Content-Type": body instanceof Uint8Array ? "application/octet-stream" : "application/json"},
    body: body instanceof Uint8Array ? new Uint8Array(body) : body === undefined ? undefined : JSON.stringify(body,checked)
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new APIError(response.status, typeof detail === "string" && /^[a-z_]{1,64}$/.test(detail)
      ? detail : "request_failed");
  }
  return JSON.parse(await response.text(),checked) as T;
}
function query(params: Record<string, string|number|undefined|null>) {
  const entries = Object.entries(params).filter(([,v]) => v !== undefined && v !== null)
    .map(([k,v]) => [k, String(v)]);
  return entries.length ? "?" + new URLSearchParams(entries) : "";
}
function base64(content: Uint8Array) {
  let text = "";
  for (let i = 0; i < content.length; i += 0x8000) text += String.fromCharCode(...content.subarray(i, i + 0x8000));
  return btoa(text);
}
class Product {
  constructor(protected readonly call: Call, protected readonly root: string) {}
  /** Newest first. */
  list(limit = 50, offset = 0) { return this.call<Page>("GET", this.root + query({limit, offset})); }
}
export class FailureBank extends Product {
  record(c:{task:string; environment:string; model:string; method:string; cause:string}) {
    return this.call<{id:string}>("POST", this.root, c);
  }
  /** Observer key only. */
  resolve(failure:string, method:string, sha256:string) {
    return this.call<{id:string}>("POST", this.root+"/"+id(failure)+"/resolution", {method, sha256});
  }
  search(q:{query:string; environment:string; method?:string; limit?:number}) {
    return this.call<Json[]>("POST", this.root+"/search", q);
  }
  statistics(q:{environment?:string; method?:string; successes?:number} = {}) {
    return this.call<Json>("GET", this.root+"/statistics"+query(q));
  }
  setCompatibility(method:string, keys:string[]) {
    return this.call<{id:string}>("POST", this.root+"/compatibility", {method, keys});
  }
  observeAttempt(cohort:Json, attempt_id:string, failed:boolean) {
    return this.call<Json>("POST", this.root+"/attempts", {cohort, attempt_id, failed});
  }
  cohort(cohort:string) { return this.call<Json>("GET", this.root+"/cohorts/"+id(cohort)); }
}
export class DatasetPassport extends Product {
  register(content:Uint8Array, d:{source:string; license:string; personal_data:boolean|"yes"|"no"|"unknown"}) {
    return this.call<{id:string}>("POST", this.root+"/register", {content_b64: base64(content), ...d});
  }
  addVersion(dataset:string, content:Uint8Array, transformation:string) {
    return this.call<Json>("POST", this.root+"/"+id(dataset)+"/versions", {content_b64: base64(content), transformation});
  }
  verify(dataset:string, content:Uint8Array, version?:number) {
    return this.call<Json & {matches:boolean}>("POST", this.root+"/"+id(dataset)+"/verify", {content_b64: base64(content), version});
  }
  fingerprintStream(content:Uint8Array, index?:number) {
    if (!(content instanceof Uint8Array)) throw TypeError("Expected bytes");
    return this.call<Json & {index?:number; path?:string[]; sha256:string; merkle_root:string}>(
      "POST", this.root+"/fingerprint-stream"+query({index}), content);
  }
  verifyBlock(dataset:string, content:Uint8Array, index:number, path:string[], version?:number) {
    return this.call<{matches:boolean}>("POST", this.root+"/"+id(dataset)+"/verify-block",
      {content_b64:base64(content),index,path,version});
  }
  lineage(dataset:string) { return this.call<Json[]>("GET", this.root+"/"+id(dataset)+"/lineage"); }
  /** Open the zCDP budget of a dataset. Later calls can only lower it. */
  setPrivacyBudget(dataset:string, rho_micro:number, unit:string) {
    return this.call<Json>("POST", this.root+"/"+id(dataset)+"/privacy", {rho_micro, unit});
  }
  privacyBudget(dataset:string) { return this.call<Json>("GET", this.root+"/"+id(dataset)+"/privacy"); }
  releaseStatistics(dataset:string, spec:{request_id:string; rho_micro:number; sensitivity_squared:number; statistics:Record<string,number>}) {
    return this.call<Json & {statistics:Record<string,number>}>("POST", this.root+"/"+id(dataset)+"/privacy/releases", spec);
  }
  /** Propose a secure sum. Participants answer with the Python SDK, which holds their keys. */
  openSecureSum(dataset:string, spec:{request_id:string; participants:string[]; threshold:number; colluders:number; statistics:string[]; low:number; high:number; unit:string; sensitivity_squared:number; rho_micro:number}) {
    return this.call<Json & {id:string; status:string}>("POST", this.root+"/"+id(dataset)+"/secure-sums", spec);
  }
  secureSum(dataset:string, round:string) {
    return this.call<Json & {id:string; status:"open"|"published"|"failed"; step:string|null}>("GET", this.root+"/"+id(dataset)+"/secure-sums/"+id(round));
  }
  closeSecureSumStep(dataset:string, round:string, step:"keys"|"shares"|"masked"|"confirm"|"unmask") {
    return this.call<Json & {id:string; status:string}>("POST", this.root+"/"+id(dataset)+"/secure-sums/"+id(round)+"/close", {step});
  }
  passport(dataset:string) { return this.call<Json>("GET", this.root+"/"+id(dataset)+"/passport"); }
}
export class AgentTransfer extends Product {
  validate(manifest:Json) { return this.call<Record<string,string[]>>("POST", this.root+"/validate", manifest); }
  export(manifest:Json) { return this.call<Json & {id:string}>("POST", this.root+"/export", manifest); }
  import(manifest:Json, contents?:Record<string,Uint8Array>) {
    const body = contents ? {...manifest, content_b64: Object.fromEntries(Object.entries(contents).map(([k,v])=>[k,base64(v)]))} : manifest;
    return this.call<Json>("POST", this.root+"/import", body);
  }
  get(transfer:string) { return this.call<Json>("GET", this.root+"/"+id(transfer)); }
  revalidate(transfer:string, r:{current:Json; authorized:string[]; external?:string[]; contents?:Record<string,Uint8Array>}) {
    const {contents={},current,authorized,external=[]}=r;
    const content_b64=Object.fromEntries(Object.entries(contents).map(([k,v])=>[k,base64(v)]));
    return this.call<Json>("POST", this.root+"/"+id(transfer)+"/revalidate", {current,authorized,external,content_b64});
  }
}
export class ExperimentVault extends Product {
  create(spec:Json) { return this.call<{id:string}>("POST", this.root, spec); }
  addArtifact(experiment:string, name:string, sha256:string) {
    return this.call<Json>("POST", this.root+"/"+id(experiment)+"/artifacts", {name, sha256});
  }
  addMetrics(experiment:string, m:{series:"reference"|"observed"; values:(number|string)[]} & Json) {
    return this.call<Json>("POST", this.root+"/"+id(experiment)+"/metrics", m);
  }
  manifest(experiment:string) { return this.call<Json>("GET", this.root+"/"+id(experiment)+"/manifest"); }
  compare(experiment:string) { return this.call<Json>("GET", this.root+"/"+id(experiment)+"/compare"); }
}
export class KnowledgeExpiration extends Product {
  create(s:{source:string; version:string; ttl_seconds:number} & Json) {
    return this.call<{id:string}>("POST", this.root, s);
  }
  status(knowledge:string, source_version?:string) {
    return this.call<Json>("GET", this.root+"/"+id(knowledge)+"/status"+query({source_version}));
  }
  refresh(knowledge:string, version:string, interval:{valid_from?:string; valid_until?:string} = {}) {
    return this.call<{id:string}>("POST", this.root+"/"+id(knowledge)+"/refresh", {version, ...interval});
  }
  invalidate(knowledge:string, interval?:{valid_from?:string; valid_until?:string}) {
    return this.call<{id:string}>("POST", this.root+"/"+id(knowledge)+"/invalidate", interval);
  }
  history(knowledge:string) { return this.call<Json[]>("GET", this.root+"/"+id(knowledge)+"/history"); }
  expired() { return this.call<Json[]>("GET", this.root+"/expired"); }
  registerSourceDescription(s:{source_id:string; source_version:string; capabilities:string[]; media_type:string; declared_license:string}) {
    return this.call<Json>("POST", this.root+"/catalog", s);
  }
  discoverSources(capability?:string, limit=50, offset=0) {
    return this.call<Json>("GET", this.root+"/catalog"+query({capability, limit, offset}));
  }
  asOf(knowledge:string, as_known_at:string, valid_at:string, source_version?:string) {
    return this.call<Json>("GET", this.root+"/"+id(knowledge)+"/as-of"+query({as_known_at, valid_at, source_version}));
  }
}
export interface ObservedScope extends Scope {
  observer:string; separation:"distinct_member"|"same_member_explicit"|"operator_issued"|"mixed_issuer_explicit";
}
type AssuranceBase = {request_id:string;observer:string;critical?:string[];solo?:boolean;mixed_issuer_ack?:boolean};
type Artifacts = {revision:string;criterion_sha256:string;artifacts:Record<string,string>};
export type VerifyRequest = AssuranceBase & (Artifacts | {revision:string; criterion_sha256:string; criteria_items:string[]; artifacts?:never});
export type AuditRequest = AssuranceBase & {
  consent:true;strata?:Record<string,{items:string[];tolerance:number;risk:string}>;minimum_coverage:string;risk_limit:string;campaign:Artifacts & {family:string;budget:string}
};
export class Assurance<RequestSpec> {
  constructor(protected readonly call:Call,protected readonly root:"verify"|"audit") {}
  prepare(spec:RequestSpec) {return this.call<{id:string;scope:ObservedScope;observer:string}>("POST",this.root+"/prepare",spec);}
  observe(event:Observation) {return this.call<{duplicate:boolean}>("POST",this.root+"/observe",event);}
  status(job:string) {return this.call<Json>("GET",this.root+"/"+id(job)+"/status");}
  finalize(job:string) {return this.call<Json>("POST",this.root+"/"+id(job)+"/finalize");}
  certificate(job:string) {return this.call<Envelope>("POST",this.root+"/"+id(job)+"/certificate");}
  check(job:string,certificate:Envelope) {return this.call<Verification>("POST",this.root+"/"+id(job)+"/check",certificate);}
  revoke(job:string,reason:string) {return this.call<Json>("POST",this.root+"/"+id(job)+"/revoke",{reason});}
}
export class AuditCampaign extends Assurance<AuditRequest> {
  constructor(call:Call) {super(call,"audit");}
  start(job:string) {return this.call<AuditStatus>("POST","audit/"+id(job)+"/start");}
  reevaluationPlan(spec:ReevaluationPlan) {return this.call<ReevaluationAnalysis>("POST","audit/reevaluation-plan",spec);}
  reevaluationResult(plan:string) {return this.call<ReevaluationAnalysis>("GET","audit/reevaluation-plan/"+id(plan));}
}

export type ReevaluationPlan = {request_id:string; cap_ppm:number;
  strata:Record<string,{mass_ppm:number;transported_upper_ppm?:number|null;fresh_target_ppm:number;cost_micros:number}>};
export interface ReevaluationAnalysis {id:string;input_sha256:string;capability:"audit";result:Json}
export interface Analysis {id:string;input_sha256:string;capability:"independence"|"topology";result:Json}
type Revision = {workspace:string; task:string; revision:number};
type Fenced = Revision & {epoch:number};
export type SyncCommand = {request_id:string} & (
  | {op:"create_workspace"; members:string[]; agent_names?:Record<string,string>}
  | {op:"set_agent_names"; workspace:string; directory_revision:number; agent_names:Record<string,string>}
  | {op:"send_message"; workspace:string; text:string; to?:string;
     kind?:"note"|"review_request"|"handoff"|"alert"; task?:string}
  | {op:"ack"; workspace:string; seq:number}
  | {op:"presence"; workspace:string; status:"active"|"busy"|"limited"|"offline"; note?:string}
  | {op:"reserve"; epochs?:Record<string,number>; workspace:string; resources:string[]; lease_seconds?:number; purpose?:string}
  | {op:"release"; workspace:string; resources:string[]; epochs:Record<string,number>}
  | (Fenced & {op:"release_task"})
  | {op:"add_task"; workspace:string; task:string; input_sha256:string; dependencies?:string[]}
  | (Revision & {op:"revise_task"; input_sha256:string})
  | (Revision & {op:"claim_task"; lease_seconds?:number})
  | (Fenced & {op:"heartbeat"; lease_seconds?:number})
  | (Fenced & {op:"submit_result"; result_sha256:string})
  | (Fenced & {op:"request_review"})
  | (Fenced & {op:"review"; result_sha256:string; verdict:"approve"|"reject"})
);

export interface PulseSession {
  request_id:string; model_revision:string; capability:string; protocol_sha256:string;
  observer:string; target_ppm:number; ttl_seconds:number; items:Record<string,number|null>;
  wait_seconds?:number;
  solo?:boolean; mixed_issuer_ack?:boolean;
  verify?:{revision:string; criterion_sha256:string};
  strata?:Record<string,string>;
}
export interface PulseOutcome {
  event_id:string; item:string; previous_revision:number; evidence_sha256?:string;
  outcome?:"success"|"failure"|"unknown"|"indirect"|"contradictory";
  verify_job?:string;
}
export interface SignalPublication {
  event_id:string; fact:string; previous_version?:string|null; version:string; observed_at:string;
  ttl_seconds:number; present:boolean; coverage_complete?:boolean; invalidated?:boolean;
}
export class Signal {
  constructor(private readonly call:Call) {}
  registerFeed(spec:{request_id:string; publisher:string}) {
    return this.call<{id:string;registered_at_us:number;publisher:string}>("POST","audit/signal/feeds",spec);
  }
  publish(feed:string,publication:SignalPublication) {
    return this.call<Json>("POST","audit/signal/"+id(feed)+"/observe",publication);
  }
  changeAuthority(feed:string,previous:string,publisher:string) {
    return this.call<Json>("POST","audit/signal/"+id(feed)+"/authority",{previous,publisher});
  }
  /** wait (seconds, at most 10): an empty page waits for a publication. */
  changes(feed:string,after?:number,limit?:number,wait?:number) {
    return this.call<{events:Json[];next:number;has_more:boolean;cursor:number;head:number}>(
      "GET","audit/signal/"+id(feed)+"/changes"+query({after,limit,wait}));
  }
  ack(feed:string,cursor:number) {
    return this.call<{cursor:number;head:number}>("POST","audit/signal/"+id(feed)+"/ack",{cursor});
  }
  cursor(feed:string) {
    return this.call<{cursor:number;head:number}>("GET","audit/signal/"+id(feed)+"/cursor");
  }
  recheck(feed:string,claims:Json,atSeq?:number) {
    return this.call<Json>("POST","audit/signal/"+id(feed)+"/recheck",atSeq===undefined?{claims}:{claims,at_seq:atSeq});
  }
}
export type Premise =
  | {kind:"fact";feed:string;fact:string;match?:"exact"|"content"|"any";version?:string}
  | {kind:"claim";claim:string;statement_sha256?:string};
export interface Conclusion {
  request_id:string;claim:string;branch?:string;previous_revision?:number;statement_sha256:string;
  supports:Premise[][];excludes?:Premise[];weight?:number;cost?:number;
}
/** Durable, revisable conclusions over Signal facts, with correction notices. */
export class ConclusionWeb {
  constructor(private readonly call:Call) {}
  create(request_id:string,feeds:string[]) {
    return this.call<{id:string;feeds:string[]}>("POST","audit/web",{request_id,feeds});
  }
  publish(web:string,conclusion:Conclusion) {
    return this.call<Json>("POST","audit/web/"+id(web)+"/conclusions",conclusion);
  }
  withdraw(web:string,withdrawal:{request_id:string;claim:string;branch?:string;previous_revision:number;reason:string}) {
    return this.call<Json>("POST","audit/web/"+id(web)+"/withdraw",withdrawal);
  }
  /** Apply source corrections, authority changes and expirations. */
  refresh(web:string) { return this.call<Json>("POST","audit/web/"+id(web)+"/refresh"); }
  /** Act on a verdict only when `current` is true. */
  read(web:string,claim:string) {
    return this.call<Json & {status:string;current:boolean}>("GET","audit/web/"+id(web)+"/conclusions"+query({claim}));
  }
  history(web:string,claim:string,after=0) {
    return this.call<Json>("GET","audit/web/"+id(web)+"/history"+query({claim,after}));
  }
  notices(web:string,after?:number,limit?:number) {
    return this.call<Json>("GET","audit/web/"+id(web)+"/notices"+query({after,limit}));
  }
  ack(web:string,cursor:number) { return this.call<Json>("POST","audit/web/"+id(web)+"/ack",{cursor}); }
  agenda(web:string,budget:number) {
    return this.call<Json>("GET","audit/web/"+id(web)+"/agenda"+query({budget}));
  }
}
export interface AutonomyPolicy {
  request_id:string;agent:string;observer:string;capability:string;model_revision:string;
  levels:{name:string;max_failure_ppm:number;max_loss:number;audit_ppm:number;irreversible?:boolean}[];
  risk_ppm:number;alarm_run:number;evidence_ttl_seconds:number;
}
/** Graduated autonomy: permits, approvals and observed outcomes for one ladder. */
export class Autonomy {
  constructor(private readonly call:Call) {}
  create(policy:AutonomyPolicy) { return this.call<Json & {id:string}>("POST","audit/autonomy",policy); }
  status(ladder:string) { return this.call<Json>("GET","audit/autonomy/"+id(ladder)); }
  /** Never show `audited` to the agent: the draw must not influence its action. */
  requestPermit(ladder:string,request:{request_id:string;action_sha256:string;loss:number;reversible:boolean;valid_seconds?:number;outcome_seconds?:number}) {
    return this.call<Json>("POST","audit/autonomy/"+id(ladder)+"/permits",request);
  }
  permits(ladder:string,state?:string,limit=50) {
    return this.call<Json>("GET","audit/autonomy/"+id(ladder)+"/permits"+query({state,limit}));
  }
  approve(ladder:string,permit:string) {
    return this.call<Json>("POST","audit/autonomy/"+id(ladder)+"/permits/"+id(permit)+"/approve");
  }
  /** Consume a permit once, immediately before the effect. */
  redeem(ladder:string,permit:string,action_sha256:string) {
    return this.call<Json>("POST","audit/autonomy/"+id(ladder)+"/permits/"+id(permit)+"/redeem",{action_sha256});
  }
  /** Run a host-supplied effect once after redeeming the permit for a private copy of its bytes. */
  async execute<T>(ladder:string, permit:string, action:Uint8Array, effect:(payload:Uint8Array)=>T):Promise<Awaited<T>> {
    if (!(action instanceof Uint8Array) || typeof effect !== "function")
      throw TypeError("expected action bytes and a callable effect");
    const payload = new Uint8Array(action);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256",payload));
    const digest = Array.from(hash,byte=>byte.toString(16).padStart(2,"0")).join("");
    const receipt = await this.redeem(ladder,permit,digest);
    if (receipt.id !== permit || receipt.state !== "redeemed" || receipt.action_sha256 !== digest)
      throw Error("invalid redemption receipt");
    return await effect(payload);
  }
  observe(ladder:string,outcome:{permit:string;outcome:"success"|"failure"|"critical";evidence_sha256:string}) {
    return this.call<Json>("POST","audit/autonomy/"+id(ladder)+"/observe",outcome);
  }
  reset(ladder:string,model_revision:string,reason:string) {
    return this.call<Json>("POST","audit/autonomy/"+id(ladder)+"/reset",{model_revision,reason});
  }
}
/** One node's verified knowledge logs. Entries are signed with the Python protocol library. */
export class Federation {
  constructor(private readonly call:Call) {}
  trust(spec:{public_key:string;namespaces:string[];max_silence_seconds:number}) {
    return this.call<Json & {issuer:string}>("POST","knowledge/federation/issuers",spec);
  }
  setState(issuer:string,state:"active"|"suspended") {
    return this.call<Json>("POST","knowledge/federation/issuers/state",{issuer,state});
  }
  heads() { return this.call<{heads:Json[]}>("GET","knowledge/federation/heads"); }
  entries(issuer:string,after=0,limit=100) {
    return this.call<{entries:Json[];has_more:boolean;fork_evidence:Json[]}>(
      "GET","knowledge/federation/entries"+query({issuer,after,limit}));
  }
  append(entries:Json[]) {
    return this.call<{accepted:number;state:string;rejected:string|null}&Json>("POST","knowledge/federation/entries",{entries});
  }
  resolve(subject:string) {
    return this.call<Json & {status:"agreed"|"conflict"|"unresolved"}>("GET","knowledge/federation/resolve"+query({subject}));
  }
}
export class Pulse {
  constructor(private readonly call:Call) {}
  freezeMission(spec:Json) { return this.call<Json & {id:string}>("POST","audit/pulse/missions",spec); }
  missionStatus(mission:string) { return this.call<Json>("GET","audit/pulse/missions/"+id(mission)); }
  registerSession(spec:PulseSession) {
    return this.call<{id:string;plan_sha256:string;separation:string;registered_at_us:number}>("POST","audit/pulse/sessions",spec);
  }
  recordVerifiedOutcome(session:string,event:PulseOutcome) {
    return this.call<PulseOutcome & {revision:number;seq:number;received_at_us:number;expires_at_us:number}>("POST","audit/pulse/"+id(session)+"/observe",event);
  }
  capabilityStatus(session:string,asOfUs?:number) {
    return this.call<Json>("GET","audit/pulse/"+id(session)+"/status"+(asOfUs===undefined?"":query({as_of_us:asOfUs})));
  }
  capabilityHistory(session:string,after=0) {
    return this.call<Json>("GET","audit/pulse/"+id(session)+"/history"+query({after}));
  }
  compareSessions(baseline:string,candidate:string) {
    return this.call<Json>("GET","audit/pulse/"+id(baseline)+"/compare/"+id(candidate));
  }
  compareStandardized(baseline:string,candidate:string) {
    return this.call<Json>("GET","audit/pulse/"+id(baseline)+"/standardized/"+id(candidate));
  }
}

export type MeasurementReading = {revision:number;epoch:number;value:string;observed_at:string;evidence_sha256:string};
export type ComputationSpec = {request_id:string;values:Record<string,number>;nodes:Record<string,{operation:"sum"|"product"|"min"|"max"|"bit_and"|"bit_or"|"bit_xor"|"difference"|"quotient"|"remainder"|"equal"|"less"|"select";parents:string[]}>;outputs:string[];max_result_bits?:number};

export class Client {
  readonly #base: string;
  readonly #key: string;
  readonly #timeout: number;
  readonly failures: FailureBank;
  readonly datasets: DatasetPassport;
  readonly transfers: AgentTransfer;
  readonly verify: Assurance<VerifyRequest>;
  readonly auditCampaign: AuditCampaign;
  readonly pulse: Pulse;
  readonly signal: Signal;
  readonly web: ConclusionWeb;
  readonly autonomy: Autonomy;
  readonly federation: Federation;
  readonly experiments: ExperimentVault;
  readonly knowledge: KnowledgeExpiration;
  constructor(url: string, apiKey: string, timeoutMs = 15000) {
    this.#base = endpoint(url);
    if (!apiKey || /\s/.test(apiKey)) throw TypeError("Invalid API key format");
    this.#key = apiKey;
    this.#timeout = timeoutMs;
    const call: Call = (method, path, body) => this.#call(method, path, body);
    this.failures = new FailureBank(call, "failures");
    this.datasets = new DatasetPassport(call, "datasets");
    this.transfers = new AgentTransfer(call, "transfers");
    this.verify = new Assurance<VerifyRequest>(call,"verify");
    this.auditCampaign = new AuditCampaign(call);
    this.pulse = new Pulse(call);
    this.signal = new Signal(call);
    this.web = new ConclusionWeb(call);
    this.autonomy = new Autonomy(call);
    this.federation = new Federation(call);
    this.experiments = new ExperimentVault(call, "experiments");
    this.knowledge = new KnowledgeExpiration(call, "knowledge");
  }

  #call<T>(method: "GET"|"POST"|"DELETE", path: string, body?: unknown): Promise<T> {
    return send<T>(this.#base, {"X-API-Key": this.#key}, this.#timeout, method, path, body);
  }
  preview(spec:{request_id:string;resources:Record<string,{version:string;parents?:string[];cost_micros:number}>;alternatives:Record<string,Record<string,{expected:string;replacement:string}>>;authorized:string[];budget_micros:number;scenarios?:Record<string,{versions?:Record<string,string>;unavailable?:string[];revoked?:string[];fail_before?:string}>}) {
    return this.#call<Json>("POST","audit/preview",spec);
  }
  previewResult(key:string){return this.#call<Json>("GET","audit/preview/"+id(key));}
  setAttentionPolicy(spec:{workspace:string;budget:number;interval_seconds:number;discipline?:"strict"|"fair"}) {
    return this.#call<Json>("POST","sync/attention/policy",spec);
  }
  requestAttention(spec:{workspace:string;recipient:string;request_id:string;text:string;priority:number;cost:number;deadline:string}) {
    return this.#call<Json>("POST","sync/attention",spec);
  }
  drainAttention(workspace:string) {
    return this.#call<Json>("POST","sync/attention/drain",{workspace});
  }
  createFlowTree(spec:{request_id:string;flow:string;rights:string[];budget:number;deadline:string;model?:string}) {
    return this.#call<Json>("POST","sync/flows",spec);
  }
  flowOperation(tree:string,operation:FlowOperation) {
    return this.#call<Json>("POST","sync/flows/"+id(tree)+"/ops",operation);
  }
  publishResourceOffer(workspace:string,spec:{request_id:string;resource:string;epoch:number;wants:string[]}) {
    return this.#call<Json>("POST","sync/exchanges/"+id(workspace)+"/offers",spec);
  }
  withdrawResourceOffer(workspace:string,offerId:string) {
    return this.#call<Json>("POST","sync/exchanges/"+id(workspace)+"/offers/"+id(offerId)+"/withdraw");
  }
  discoverExchangeCycle(workspace:string) {
    return this.#call<Json>("GET","sync/exchanges/"+id(workspace));
  }
  acceptExchange(workspace:string,cycle:string) {
    return this.#call<Json>("POST","sync/exchanges/"+id(workspace)+"/"+id(cycle)+"/accept");
  }
  verifyExchangeCompletion(workspace:string,cycle:string) {
    return this.#call<Json>("GET","sync/exchanges/"+id(workspace)+"/"+id(cycle));
  }
  grantPreviewState(spec:{request_id:string;tree:string;node:string;epoch:number;beneficiary:string;
      preview_id:string;alternative:string;scenario:string;expires_at:string}) {
    return this.#call<Json>("POST","sync/preview-grants",spec);
  }
  usePreviewGrant(grantId:string) {
    return this.#call<Json>("POST","sync/preview-grants/"+id(grantId)+"/use");
  }
  revokePreviewGrant(grantId:string) {
    return this.#call<Json>("POST","sync/preview-grants/"+id(grantId)+"/withdraw");
  }
  flowTree(tree:string) {return this.#call<Json>("GET","sync/flows/"+id(tree));}
  escalatePreview(spec:{workspace:string;recipient:string;request_id:string;priority:number;cost:number;deadline:string;preview_id:string;alternative:string;scenario:string}) {
    return this.#call<Json>("POST","sync/attention/from-preview",spec);
  }
  submitResourceInventory(spec:{workspace:string;observations:{resource:string;owner:string;epoch:number;observed_at:string;exists:boolean}[]}) {
    return this.#call<Json>("POST","sync/lifecycle/inventories",spec);
  }
  inspectResourceInventory(spec:{workspace:string;inventory:string;max_age_seconds:number}) {
    return this.#call<Json>("POST","sync/lifecycle/inspect-inventory",spec);
  }
  inspectResourceLifecycle(spec:{workspace:string;observations:{resource:string;owner:string;epoch:number;observed_at:string;exists:boolean}[];max_age_seconds:number}) {
    return this.#call<Json>("POST","sync/lifecycle",spec);
  }
  publishCachedArtifact(spec:{feed:string;fact:string;artifact_sha256:string;content_b64:string}) {
    return this.#call<Json>("POST","audit/cache",spec);
  }
  checkCachedArtifacts(items:{id:string;artifact_sha256:string}[]) {
    return this.#call<Json>("POST","audit/cache/check",{items});
  }
  cachedArtifact(key:string){return this.#call<Json>("GET","audit/cache/"+id(key));}
  /** Live agents with this name in every workspace you belong to. */
  findAgent(name:string){return this.#call<Json>("GET","sync/directory/agents/"+id(name));}
  /** resolveCapability over every workspace you belong to. */
  findCapability(capability:string, filters:{version?:string;protocol?:"rest"|"mcp"|"python"|"typescript";min_units?:number;max_unit_cost_micros?:number}={}) {
    return this.#call<Json>("GET","sync/directory/capabilities/"+id(capability)+query(filters));
  }
  resolveAgent(workspace:string,name:string){return this.#call<Json>("GET","sync/"+id(workspace)+"/resolve/"+id(name));}
  registerCapability(workspace:string, spec:{resource:string;epoch:number;capability:string;version:string;protocol:"rest"|"mcp"|"python"|"typescript";unit_cost_micros:number;max_units:number}) {
    return this.#call<Json>("POST","sync/"+id(workspace)+"/capabilities",spec);
  }
  resolveCapability(workspace:string, capability:string, filters:{version?:string;protocol?:"rest"|"mcp"|"python"|"typescript";min_units?:number;max_unit_cost_micros?:number}={}) {
    return this.#call<Json>("GET","sync/"+id(workspace)+"/capabilities/"+id(capability)+query(filters));
  }
  reservationFlow(workspace:string, resources:string[]) {
    return this.#call<Json>("POST","sync/"+id(workspace)+"/reservation-flow",{resources});
  }
  counterfactual(spec:Json){return this.#call<Json>("POST","audit/counterfactual",spec);}
  counterfactualResult(key:string){return this.#call<Json>("GET","audit/counterfactual/"+id(key));}
  causalBounds(spec:Json){return this.#call<Json>("POST","audit/causal-bounds",spec);}
  causalBoundsResult(key:string){return this.#call<Json>("GET","audit/causal-bounds/"+id(key));}
  assessDrift(spec:{request_id:string;target_ppm:number;risk_ppm:number;observations:{unit:string;outcome:boolean|null}[]}) {
    return this.#call<Json>("POST","audit/drift",spec);
  }
  driftResult(key:string){return this.#call<Json>("GET","audit/drift/"+id(key));}
  freezeTrial(spec:{request_id:string;capability:string;protocol_sha256:string;arms:Record<string,string>;baseline:string;strata:Record<string,number>;target_ppm:number;retire_below_ppm:number;risk_ppm:number;units_per_stratum:number;criterion_sha256:string|null;ttl_seconds:number;wait_seconds:number;allow_solo?:boolean}) {
    return this.#call<Json>("POST","audit/pulse/trials",spec);
  }
  attachTrialSession(trial:string,session_id:string){return this.#call<Json>("POST","audit/pulse/trials/"+id(trial)+"/sessions",{session_id});}
  trialMonitor(trial:string,arm:string,stratum:string) {
    return this.#call<Json>("GET","audit/pulse/trials/"+id(trial)+"/monitor"+query({arm,stratum}));
  }
  trialEvaluation(trial:string,asOfUs?:number){return this.#call<Json>("GET","audit/pulse/trials/"+id(trial)+"/evaluation"+query({as_of_us:asOfUs}));}
  poolTrial(trial:string,partners:string[],min_contributors=3){return this.#call<Json>("POST","audit/pulse/trials/"+id(trial)+"/pool",{partners,min_contributors});}
  revokeTrialPool(trial:string){return this.#call<Json>("POST","audit/pulse/trials/"+id(trial)+"/pool/revoke");}
  pooledTrial(trial:string){return this.#call<Json>("GET","audit/pulse/trials/"+id(trial)+"/pool");}
  evaluateComputation(spec:ComputationSpec) {
    return this.#call<Json>("POST","audit/computation",spec);
  }
  compactComputation(spec:ComputationSpec) {
    return this.#call<Json>("POST","audit/compact-computation",spec);
  }
  compactComputationResult(key:string){return this.#call<Json>("GET","audit/compact-computation/"+id(key));}
  computationResult(key:string){return this.#call<Json>("GET","audit/computation/"+id(key));}
  requestObservation(spec:{request_id:string;workspace:string;measurement:string;unit:string;max_age_seconds:number;deadline:string;plan_id?:string}) {
    return this.#call<Json>("POST","sync/observations",spec);
  }
  collectObservation(key:string, reading:MeasurementReading){return this.#call<Json>("POST","sync/observations/"+id(key)+"/collect",reading);}
  validateObservation(key:string, reading:MeasurementReading){return this.#call<Json>("POST","sync/observations/"+id(key)+"/validate",reading);}
  observationStatus(key:string){return this.#call<Json>("GET","sync/observations/"+id(key));}
  planObservations(spec:{request_id:string;unit:string;worlds:{name:string;weight:number;losses:Record<string,number>;outcomes:Record<string,string>}[];costs:Record<string,number>;budget:number;horizon:number;max_states?:number}) {
    return this.#call<Json>("POST","audit/observation-plan",spec);
  }
  allocateObservations(spec:{request_id:string;unit:string;strata:Record<string,{weight:number;current:number;maximum:number;unit_cost:number;variance_upper_ppm?:number}>;budget:number;max_transitions?:number}) {
    return this.#call<Json>("POST","audit/allocation",spec);
  }
  allocationResult(key:string){return this.#call<Json>("GET","audit/allocation/"+id(key));}
  forecastFailures(spec:{request_id:string;features?:string[];window_size?:number|null;history?:{unit:string;signals?:Record<string,string>;failed:boolean|null}[];queries?:{unit:string;signals?:Record<string,string>}[]}) {
    return this.#call<Json>("POST","audit/prediction",spec);
  }
  predictionResult(key:string){return this.#call<Json>("GET","audit/prediction/"+id(key));}
  planAdaptiveTest(spec:{
    request_id:string;unit:string;prior:{ability_milli:number;weight:number}[];
    items:Record<string,{kind:"2pl";difficulty_milli:number;discrimination_milli?:number;cost:number}|
                        {kind:"table";success_ppm:number[];cost:number}>;
    observed?:Record<string,boolean>;budget:number;horizon:number;max_states?:number
  }) {
    return this.#call<Json>("POST","audit/adaptive-test",spec);
  }
  adaptiveTestResult(key:string){return this.#call<Json>("GET","audit/adaptive-test/"+id(key));}
  collectiveAdvice(spec:{
    request_id:string;classes:string[];answers:Record<string,Record<string,string>>;
    iterations?:number;diagnostic?:"disabled"|"symmetric_errors"
  }) {
    return this.#call<Json>("POST","audit/collective-advice",spec);
  }
  collectiveAdviceResult(key:string){return this.#call<Json>("GET","audit/collective-advice/"+id(key));}
  observationPlanResult(key:string){return this.#call<Json>("GET","audit/observation-plan/"+id(key));}
  recheck(spec:{facts:Json;claims:Json}) {return this.#call<Json>("POST","audit/recheck",spec);}
  runtimeObserve(job:string, fact:{scope:ObservedScope;item:string;seq:number;at_ms:number;expires_ms?:number;binding_sha256:string;kind:"approval_observed"|"cancel_requested"|"intent_changed"|"dispatched"|"timeout"|"applied"|"refused"}) {
    return this.#call<Json>("POST","verify/runtime/"+id(job)+"/observe",fact);
  }
  runtimeStatus(job:string,item:string) {return this.#call<Json>("GET","verify/runtime/"+id(job)+"/status"+query({item}));}
  analyzeIndependence(spec:{request_id:string;graph:Record<string,string[]>;origins:Record<string,string>;evidence:string[];failed?:string[]}) {
    return this.#call<Analysis>("POST","independence/analyze",spec);
  }
  qualifyQuorum(spec:{request_id:string;graph:Record<string,string[]>;origins:Record<string,string>;evidence:string[];quorum:number;domain_failures:number;individual_failures:number}) {
    return this.#call<Json>("POST","independence/quorum",spec);
  }
  independenceResult(key:string){return this.#call<Analysis>("GET","independence/"+id(key));}
  solveTopology(spec:{request_id:string;tasks:Record<string,{parents:string[];options:Record<string,{duration:number;cost:number}>}>;deadline:number;budget:number}){
    return this.#call<Analysis>("POST","topology/solve",spec);
  }
  fixedRisk(spec:{request_id:string;graph:Record<string,string[]>;sources:string[];effects:string[];risks:Record<string,number>}) {
    return this.#call<Analysis>("POST","topology/fixed-risk",spec);
  }
  topologyResult(key:string){return this.#call<Analysis>("GET","topology/"+id(key));}
  capabilities() { return this.#call<{role:string; modules:string[]; key_id:string}>("GET","capabilities"); }
  sync(command:SyncCommand) { return this.#call<Json>("POST","sync",command); }
  syncTaskStatus(workspace:string, task:string) {
    return this.#call<Json>("GET","sync/"+id(workspace)+"/tasks/"+id(task));
  }
  syncReadMessages(workspace:string,after=0) {
    return this.#call<Json>("GET","sync/"+id(workspace)+"/messages"+query({after}));
  }
  /** Unread messages after the server-side cursor; acknowledge with sync({op:"ack",seq}). */
  /** wait (seconds, at most 10): an empty inbox waits for a message. */
  syncInbox(workspace:string,wait?:number) { return this.#call<Json>("GET","sync/"+id(workspace)+"/inbox"+query({wait})); }
  syncMembers(workspace:string) { return this.#call<Json>("GET","sync/"+id(workspace)+"/members"); }
  syncTasks(workspace:string) { return this.#call<Json>("GET","sync/"+id(workspace)+"/tasks"); }
  syncReservations(workspace:string) { return this.#call<Json>("GET","sync/"+id(workspace)+"/reservations"); }
  /** R15: freeze the mission and draw the audit order. Agent events are refused afterwards. */
  startAudit(job: string) { return this.#call<AuditStatus>("POST","contracts/"+id(job)+"/audit/start"); }
  audit(job: string, options:{next?:number; unit_cost_micros?:number} = {}) {
    return this.#call<AuditStatus>("GET","contracts/"+id(job)+"/audit"+query(options));
  }
  createMission(job:{items:Record<string,number>; name?:string; critical?:string[];
                    scope?:Scope; expected_sources?:string[]}, contract:Rules) {
    return this.#call<{id:string}>("POST","contracts/missions",{job,contract});
  }
  createJob(items: Record<string,number>, name = "Mission", critical:string[] = [],
            options:{scope?:Scope; expected_sources?:string[]} = {}) {
    return this.#call<{id:string}>("POST","jobs",{items,name,critical,scope:options.scope,expected_sources:options.expected_sources});
  }
  certificate(job:string) { return this.#call<Certificate>("GET","jobs/"+id(job)+"/certificate"); }
  exportCertificate(job:string) { return this.#call<Envelope>("POST","jobs/"+id(job)+"/certificate/export"); }
  verifyCertificate(job:string,certificate:Envelope) {
    return this.#call<Verification>("POST","jobs/"+id(job)+"/certificate/verify",certificate);
  }
  revokeCertificate(job:string,reason:string) {
    return this.#call<{id:string}>("POST","jobs/"+id(job)+"/revoke-certificate",{reason});
  }
  inspectionPlan(job:string,prices:Record<string,number>,available_micros?:number) {
    return this.#call<{status:"optimistic"|"infeasible"|"resolve_conflicts"; items?:string[];
      cost_micros?:number; within_declared_allowance?:boolean|null; exceeds_contract_even_at_lower_bound?:boolean}>(
        "POST","jobs/"+id(job)+"/inspection-plan",{prices,available_micros});
  }
  listJobs(limit = 50, offset = 0) {
    return this.#call<Receipt[]>("GET","jobs?" + new URLSearchParams({limit:String(limit),offset:String(offset)}));
  }
  record(event: Observation) { return this.#call<{duplicate:boolean}>("POST","events",event); }
  closeJob(job: string) { return this.#call<Receipt>("POST","jobs/"+id(job)+"/close"); }
  replay(job: string) { return this.#call<Replay>("GET","jobs/"+id(job)+"/replay"); }
  coverage(job: string) { return this.#call<Receipt>("GET","coverage/jobs/"+id(job)); }
  missing(job: string) { return this.#call<{items:string[]}>("GET","coverage/jobs/"+id(job)+"/missing"); }
  discrepancies(job: string) {
    return this.#call<{overclaimed_items:string[];critical_missing:string[];failed_items:string[]}>(
      "GET","coverage/jobs/"+id(job)+"/discrepancies");
  }
  createContract(job: string, rules: Rules = {}) {
    return this.#call<{id:string}>("POST","contracts",{...rules,job_id:job});
  }
  validate(job: string) { return this.#call<Report>("POST","contracts/"+id(job)+"/validate"); }
  report(job: string) { return this.#call<Report>("GET","contracts/"+id(job)+"/report"); }
  violations(job: string) { return this.#call<{violations:string[]}>("GET","contracts/"+id(job)+"/violations"); }
  budget(job: string, limit_micros: number) {
    return this.#call<{job_id:string;limit_micros:number}>("POST","economics/budgets",{job_id:job,limit_micros});
  }
  costs(job: string) {
    return this.#call<Bill & {currency:"EUR"; limit_micros:number|null; over_budget:boolean; micros_per_validated_item?:{num:string;den:string}|null}>("GET","economics/jobs/"+id(job));
  }
  compare() {
    return this.#call<{currency:"EUR"; by_model:Record<string,number>; evaluated_jobs:number;
      validated_jobs:number; micros_per_validated_item?:{num:string;den:string}|null; cost_per_validated_job_micros:number|null}>("GET","economics/compare");
  }
  forecast(jobs = 1) {
    return this.#call<{currency:"EUR"; jobs:number; sample:number; forecast_micros:number|null}>(
      "GET","economics/forecast?jobs="+encodeURIComponent(jobs));
  }
}

/** Account plane for humans (signup, organizations, API keys, usage). The session stays in memory. */
export class AccountClient {
  readonly #base: string;
  readonly #timeout: number;
  #session?: string;
  constructor(url: string, sessionToken?: string, timeoutMs = 15000) {
    this.#base = endpoint(url);
    this.#timeout = timeoutMs;
    if (sessionToken) this.#authenticate(sessionToken);
  }
  #authenticate(token: string) {
    if (!/^ais_sess_[A-Za-z0-9_-]+$/.test(token)) throw TypeError("Invalid session token");
    this.#session = token;
  }
  #call<T>(method: "GET"|"POST"|"DELETE"|"PATCH", path: string, body?: unknown): Promise<T> {
    const headers: Record<string,string> = this.#session ? {Authorization: "Bearer " + this.#session} : {};
    return send<T>(this.#base, headers, this.#timeout, method, path, body);
  }
  async signup(email: string, password: string, organization: string) {
    const out = await this.#call<Json & {session_token:string}>("POST","account/signup",{email,password,organization});
    this.#authenticate(out.session_token);
    return out;
  }
  async login(email: string, password: string) {
    const out = await this.#call<{session_token:string; expires_at:string}>("POST","account/login",{email,password});
    this.#authenticate(out.session_token);
    return out;
  }
  async logout() {
    const result = await this.#call<{ok:true}>("POST","account/logout");
    this.#session = undefined;
    return result;
  }
  changePassword(current_password:string, new_password:string) {
    return this.#call<{ok:true}>("POST","account/password",{current_password,new_password});
  }
  verifyEmail(token: string) { return this.#call<{ok:true}>("POST","account/verify-email",{token}); }
  me() { return this.#call<Json>("GET","account/me"); }
  plans() { return this.#call<Json>("GET","plans"); }
  createOrganization(name: string) { return this.#call<Json>("POST","orgs",{name}); }
  organization(org:string) { return this.#call<Json>("GET","orgs/"+id(org)); }
  trust(org:string) { return this.#call<TrustRegistry>("GET","orgs/"+id(org)+"/trust"); }
  changeRole(org:string, user:string, role:"owner"|"admin"|"developer"|"viewer") {
    return this.#call<{user_id:string;role:string}>("PATCH","orgs/"+id(org)+"/members/"+id(user),{role});
  }
  removeMember(org:string, user:string) {
    return this.#call<{removed:string}>("DELETE","orgs/"+id(org)+"/members/"+id(user));
  }
  changePlan(org:string, plan:string) {
    return this.#call<{organization:string;plan:string;previous:string}>("POST","orgs/"+id(org)+"/subscription",{plan});
  }
  members(org: string) { return this.#call<Json[]>("GET","orgs/"+id(org)+"/members"); }
  invite(org: string, email: string, role = "developer") {
    return this.#call<Json>("POST","orgs/"+id(org)+"/invitations",{email,role});
  }
  acceptInvitation(token: string) { return this.#call<Json>("POST","account/invitations/accept",{token}); }
  apiKeys(org: string) { return this.#call<Json[]>("GET","orgs/"+id(org)+"/api-keys"); }
  /** The returned key is shown once: store it in a secret manager. */
  createApiKey(org: string, k:{name:string; role:"manager"|"agent"|"observer"|"reviewer"|"reader"; modules:string[]}) {
    return this.#call<{id:string; name:string; role:string; modules:string[]; key:string}>("POST","orgs/"+id(org)+"/api-keys",k);
  }
  revokeApiKey(org: string, keyId: string) {
    return this.#call<{id:string; revoked:boolean}>("DELETE","orgs/"+id(org)+"/api-keys/"+id(keyId));
  }
  usage(org: string, period?: string) { return this.#call<Json>("GET","orgs/"+id(org)+"/usage"+query({period})); }
  billingPreview(org: string, period?: string) {
    return this.#call<Json>("GET","orgs/"+id(org)+"/billing/preview"+query({period}));
  }
}
