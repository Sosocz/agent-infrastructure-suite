/** Client-side candidate retrieval with ordered paired anchors. */
const profile = "relative-cosine-v1";
type Vector = readonly number[];
type Anchors = readonly Vector[];

function artifactKey(alignmentId: string) {
  if (!/^[a-z0-9._-]{1,64}$/.test(alignmentId)) throw new Error("invalid alignment identifier");
  return profile + "/" + alignmentId;
}

function unit(vector: Vector) {
  if (!vector.length || vector.length > 8192 || !vector.every(Number.isFinite))
    throw new Error("invalid embedding");
  const norm = Math.hypot(...vector);
  if (!norm || !Number.isFinite(norm)) throw new Error("invalid norm");
  return vector.map(value => value / norm);
}

function directions(anchors: Anchors) {
  if (!anchors.length || anchors.length > 256) throw new Error("expected 1 to 256 ordered anchors");
  return anchors.map(unit);
}

function signature(vector: Vector, axes: Anchors) {
  const normalized = unit(vector);
  return Uint8Array.from(axes, axis => {
    if (axis.length !== normalized.length) throw new Error("embedding dimension mismatch");
    let dot = 0;
    let correction = 0;
    for (let i = 0; i < axis.length; i++) {
      const term = axis[i] * normalized[i];
      const next = dot + term;
      correction += Math.abs(dot) >= Math.abs(term) ? (dot - next) + term : (term - next) + dot;
      dot = next;
    }
    const scaled = 127 * Math.max(-1, Math.min(1, dot + correction));
    const lower = Math.floor(scaled);
    // The wire profile uses nearest integer, with ties rounded to even.
    const quantized = scaled - lower === 0.5 && lower % 2 === 0 ? lower : Math.round(scaled);
    return 127 + quantized;
  });
}

async function digest(bytes: Uint8Array<ArrayBuffer>) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(hash, byte => byte.toString(16).padStart(2, "0")).join("");
}

export async function prepareLatentTransfer(vector: Vector, anchors: Anchors, alignmentId: string,
                                           options: {retain?: boolean} = {}) {
  const key = artifactKey(alignmentId);
  const bytes = signature(vector, directions(anchors));
  const encoded = btoa(String.fromCharCode(...bytes));
  const packet = {profile, alignment_id: alignmentId, content_b64: encoded};
  return {
    manifest: {
      goal: "Experimental candidate retrieval",
      dependencies: {[key]: [] as string[], retrieve: [key]},
      completed: [key],
      artifacts: {[key]: await digest(bytes)},
      ...(options.retain ? {relative_signature: packet} : {}),
    },
    content_b64: {[key]: encoded},
  };
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("invalid transfer packet");
  return value as Record<string, unknown>;
}

export async function retrieveLatentCandidate(input: unknown, candidates: readonly Vector[],
                                              anchors: Anchors, alignmentId: string) {
  const key = artifactKey(alignmentId);
  const args = record(input);
  const manifest = record(args.manifest);
  let encoded: unknown;
  if ("content_b64" in args) {
    encoded = record(args.content_b64)[key];
  } else {
    const packet = record(manifest.relative_signature);
    if (packet.profile !== profile || packet.alignment_id !== alignmentId)
      throw new Error("relative signature missing or alignment differs");
    encoded = packet.content_b64;
  }
  if (typeof encoded !== "string" || !encoded.length || encoded.length > 344 ||
      encoded.length % 4 !== 0 || !/^[A-Za-z0-9+/]+={0,2}$/.test(encoded))
    throw new Error("invalid relative signature encoding");
  const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
  if (bytes.length !== anchors.length || bytes.includes(255) ||
      record(manifest.artifacts)[key] !== await digest(bytes))
    throw new Error("incompatible or damaged relative signature");
  if (!candidates.length) throw new Error("no candidates");
  const axes = directions(anchors);
  let nearest = 0;
  let best = Infinity;
  for (const [index, candidate] of candidates.entries()) {
    const distance = signature(candidate, axes).reduce((sum, byte, i) => sum + (byte - bytes[i]) ** 2, 0);
    if (distance < best) {
      best = distance;
      nearest = index;
    }
  }
  return nearest;
}
