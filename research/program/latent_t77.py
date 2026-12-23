"""Local-only Qwen cache experiment. Use the existing model environment.

Run with python -m research.program.latent_t77 --model PATH --revision-file PATH.
Only the requested output JSON is written. Protocol thresholds are loaded before inference.
"""

import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--revision-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol_path = Path(__file__).with_name("latent-t77-protocol.json")
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    revision = args.revision_file.read_text(encoding="utf-8").strip()
    if revision != protocol["revision"]:
        raise ValueError("unexpected_model_revision")

    import torch
    from safetensors.torch import load, save
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from transformers.cache_utils import DynamicCache

    torch.set_num_threads(protocol["threads"])
    torch.manual_seed(77)
    tokenizer = AutoTokenizer.from_pretrained(
        args.model, local_files_only=True, trust_remote_code=False
    )
    start = perf_counter()
    model = (
        AutoModelForCausalLM.from_pretrained(
            args.model,
            local_files_only=True,
            trust_remote_code=False,
            torch_dtype=torch.float32,
            attn_implementation="eager",
        )
        .to("cpu")
        .eval()
    )
    load_seconds = perf_counter() - start
    rows = []
    with torch.inference_mode():
        for repetitions in protocol["prefix_repetitions"]:
            prefix = tokenizer(protocol["prefix"] * repetitions, return_tensors="pt").input_ids
            suffix = tokenizer(protocol["suffix"], return_tensors="pt").input_ids
            complete = torch.cat((prefix, suffix), dim=1)
            start = perf_counter()
            cache = model(prefix, use_cache=True).past_key_values
            prefill_seconds = perf_counter() - start
            layers = cache.to_legacy_cache()
            tensors = {
                f"{kind}{i}": tensor.contiguous()
                for i, layer in enumerate(layers)
                for kind, tensor in zip(("k", "v"), layer, strict=True)
            }

            layer_count = len(layers)

            def restored(payload, layer_count=layer_count):
                decoded = load(payload)
                return DynamicCache.from_legacy_cache(
                    tuple((decoded[f"k{i}"], decoded[f"v{i}"]) for i in range(layer_count))
                )

            payload = save(tensors)
            roundtrip = restored(payload).to_legacy_cache()
            identical = all(
                torch.equal(a, b)
                for old, new in zip(layers, roundtrip, strict=True)
                for a, b in zip(old, new, strict=True)
            )

            def full(input_ids=complete, suffix_length=suffix.shape[1]):
                return model(input_ids, use_cache=False).logits[:, -suffix_length:]

            def transported(input_ids=suffix, source=tensors, restore=restored):
                return model(
                    input_ids, past_key_values=restore(save(source)), use_cache=True
                ).logits

            reference = full()
            candidate = transported()
            error = (reference - candidate).abs().max().item()
            agree = bool(torch.equal(reference.argmax(-1), candidate.argmax(-1)))
            timings = [[], []]
            methods = (full, transported)
            for repetition in range(protocol["warmups"] + protocol["repetitions"]):
                for index in (0, 1) if repetition % 2 == 0 else (1, 0):
                    start = perf_counter()
                    methods[index]()
                    elapsed = perf_counter() - start
                    if repetition >= protocol["warmups"]:
                        timings[index].append(elapsed)
            rows.append(
                {
                    "prefix_tokens": prefix.shape[1],
                    "suffix_tokens": suffix.shape[1],
                    "text_bytes": len((protocol["prefix"] * repetitions).encode("utf-8")),
                    "cache_bytes": len(payload),
                    "cache_roundtrip_identical": identical,
                    "max_absolute_logit_error": error,
                    "argmax_agrees": agree,
                    "meets_protocol": identical
                    and agree
                    and error <= protocol["max_absolute_logit_error"],
                    "first_prefix_prefill_seconds": prefill_seconds,
                    "full_seconds": timings[0],
                    "transport_seconds": timings[1],
                    "full_median_seconds": median(timings[0]),
                    "transport_median_seconds": median(timings[1]),
                }
            )

    report = {
        "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
        "model_sha256": sha256_file(args.model / "model.safetensors"),
        "config_sha256": sha256_file(args.model / "config.json"),
        "revision": revision,
        "model_load_seconds": load_seconds,
        "packages": {name: version(name) for name in ("torch", "transformers", "safetensors")},
        "scope": protocol["scope"],
        "tokenization": "prefix and suffix tokenized separately then concatenated",
        "dtype": protocol["dtype"],
        "device": protocol["device"],
        "all_meet_protocol": all(row["meets_protocol"] for row in rows),
        "cases": rows,
        "limits": protocol["limits"],
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"cases": len(rows), "all_meet_protocol": report["all_meet_protocol"]}))


if __name__ == "__main__":
    main()
