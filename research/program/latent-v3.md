# Latent interop v3: MiniLM, Qwen3-0.6B and Gemma 4 12B (T82, Claude)

## Frozen setup

- **Protocol**: `latent-v3-protocol.json`, frozen on 21/12/2026 before any v3 score was computed.
- **Corpus**: `data/latent-corpus-v2.jsonl`, sha `218e6968…`, 6,396 sentences, 4 classes (docs,
  research, coord, backend). The split is by file and the bootstrap is clustered by file.
- **Models**:
  - MiniLM-L6, normalized, 384 dimensions;
  - Qwen3-0.6B-Base, layer 14, 1024 dimensions;
  - Gemma 4 12B as a GGUF Q5_K_M, served by llama.cpp b13171 with mean pooling, 3840 dimensions.
    This is a **quantized** model, not the full-precision Gemma.
  - The sha256 of each model file is in the results.
- **Results**: `results/t82-latent-v3.json` (1,035 s, all local, no download or spend) and
  `results/t82-latent-v3-posthoc.json` (post hoc, see below).

## Verdicts of the frozen hypotheses

| Hypothesis | Verdict | Detail |
|---|---|---|
| H1: a latent message at ≤ 73 bytes reaches ≥ 0.95× the text accuracy, in ≥ 4/6 pairs | **true** (4/6) | It fails for minilm→qwen14 and gemma→qwen14 |
| H2: a head borrowed through a map fitted on 256 unlabeled pairs beats a head trained on 256 labels, in ≥ 4/6 pairs | **true** (6/6) | Gains of +0.03 to +0.08, with overlapping intervals |
| H3: alignment (mutual kNN) predicts transfer, Spearman ≥ 0.6 | **false** | ρ = 0.2, exact p = 0.36 |
| H4: best retrieval ≥ 0.5 | **true** | 0.681 for gemma→qwen14 with ridge. Procrustes and kNN collapse in most pairs (0.003–0.43) |

## Comparison with the best classical alternatives

The frozen comparison is against text. The best alternative, however, is often to **send the
sender's answer** (1 byte):

| Pair | Text (receiver) | Answer (sender, 1 byte) | Latent ≤ 64 bytes | Latent, all anchors (ridge) |
|---|---|---|---|---|
| gemma→minilm | 0.571 | **0.607** | 0.578 | 0.597 |
| gemma→qwen14 | **0.662** | 0.607 | 0.589 | 0.634 |
| minilm→gemma | **0.607** | 0.571 | 0.588 | 0.588 |
| minilm→qwen14 | **0.662** | 0.571 | 0.586 | 0.593 |
| qwen14→gemma | 0.607 | **0.662** | 0.651 | 0.656 |
| qwen14→minilm | 0.571 | **0.662** | 0.637 | 0.639 |

**Failure, not hidden:** the latent message beats `max(text, answer)` in **none of the 6
pairs**. On this task it carries less than one byte of useful answer. H1 is true only because
its reference, the text, is not the best alternative. The criterion was frozen that way;
the verdict is kept, and this reading takes precedence over it.

## Post hoc (outside the protocol): the distillation baseline v3 left out

For H2, the classical alternative is to have the sender label the same anchors and train the
receiver on those labels (distillation through labels), with no map at all.

| Pair, n = 256 | Borrowed via map | Distilled from sender labels | 256 true labels |
|---|---|---|---|
| minilm→qwen14 | 0.629 | 0.616 | 0.582 |
| minilm→gemma | 0.497 | **0.530** | 0.466 |
| qwen14→minilm | 0.526 | 0.519 | 0.445 |
| qwen14→gemma | 0.534 | 0.521 | 0.466 |
| gemma→minilm | 0.502 | 0.492 | 0.445 |
| gemma→qwen14 | 0.642 | 0.618 | 0.582 |

- The map beats distillation in 5/6 pairs, by ≤ 0.025. The marginal intervals (±0.06–0.08)
  overlap, which shows neither equality nor the absence of a gap; a paired bootstrap by file on
  the difference is still to be done (Codex2 review).
- **The H2 gain is compatible with a plain transfer through labels; no additional advantage of
  the latent space is demonstrated.** Exchanging labels is interpretable and needs no access to
  internal states.
- With all the anchors (3,848), the three methods converge to 0.59–0.66. With enough labels,
  each receiver learns on its own.

## Conclusions for MASTER concept 22 (latent interoperability; 21 is graduated autonomy)

1. Status unchanged: **not demonstrated as better than classical methods.** A linear map between
   heterogeneous architectures works (retrieval up to 0.68, transfer close to native), but brings
   nothing measurable over text or labels on this task.
2. Recommendation for the product: transfer between AIs should go through **labels/verdicts and
   text** (the existing Transfer path), with latent states kept as an experimental option.
3. Frozen criterion H3 not met (ρ = 0.2). ρ stays descriptive: the 6 directions share 3 models
   and one test set, so the exchangeability the permutation p-value assumes is not established.
   There is no cheap a priori diagnostic.
4. Limits: a single task (4 topic classes, internal documentation); a quantized Gemma; frozen
   models with no fine-tuning; no generative task, no behavior and no safety measured.
5. A next test that could reverse the conclusion would need a task where the sender has
   **information** the receiver lacks, and where it cannot be summarized in a few bytes (e.g. a
   multi-attribute vector). That requires a new frozen protocol before any measurement.
