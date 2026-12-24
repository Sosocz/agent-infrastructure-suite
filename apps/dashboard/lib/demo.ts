import "server-only";

/** The public live demonstration runs only when the operator configured its two keys. Read at request time. */
export function demoEnabled() {
  const e = process.env;
  return Boolean(e.AIS_API_URL && e.AIS_DEMO_MANAGER_KEY && e.AIS_DEMO_OBSERVER_KEY && e.AIS_DEMO_OBSERVER_ID);
}
