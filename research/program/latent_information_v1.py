"""Run from repository root with python -m research.program.latent_information_v1."""

import json
import random

from integrations.transfer.latent import prepare, retrieve


def run():
    rng = random.Random(2277)
    axes = [[int(i == j) for j in range(24)] for i in range(24)]
    receiver_axes = [axis[::-1] for axis in axes]
    scores = {"relative": 0, "first_attribute": 0, "packed_bits": 0}
    for _ in range(256):
        records = [[rng.choice((-1, 1)) for _ in axes] for _ in range(16)]
        target = rng.randrange(16)
        source = records[target]
        args = prepare(source, axes, "paired-axes-v1")
        selected = retrieve(args, [r[::-1] for r in records], receiver_axes, "paired-axes-v1")
        scores["relative"] += selected == target
        scores["first_attribute"] += (
            next(i for i, r in enumerate(records) if r[0] == source[0]) == target
        )
        wire = sum((x > 0) << i for i, x in enumerate(source)).to_bytes(3, "little")
        bits = int.from_bytes(wire, "little")
        decoded = [1 if bits & (1 << i) else -1 for i in range(24)]
        scores["packed_bits"] += records.index(decoded) == target
    return {
        "correct": scores,
        "trials": 256,
        "payload_bytes": {"relative": 24, "first_attribute": 1, "packed_bits": 3},
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
