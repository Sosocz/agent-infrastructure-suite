# Experimental relative embeddings in Transfer

Clients with paired anchors can retrieve candidates in a second embedding space. Both clients must agree on anchor order, source and receiver model revisions, and an alignment identifier for that configuration. These are client declarations. AIS verifies artifact integrity. It cannot certify who trained the models or whether the alignment is useful.

```python
from ais_client.latent import prepare, retrieve

sender_anchors = [[1, 0], [0, 1]]
receiver_anchors = [[0, 1, 0], [0, 0, 1]]
alignment = "demo-source-r1-target-r3-anchors-v1"
args = prepare([0, 1], sender_anchors, alignment, retain=True)
# Send args as the arguments to ais_import_transfer.
# For REST: POST /v1/transfers/import using this JSON body.
body = {**args["manifest"], "content_b64": args["content_b64"]}
# Fetch receipt with ais_get_transfer({"transfer_id": id})
# or GET /v1/transfers/{id}. Then select from receiver candidates.
def choose(receipt):
    return retrieve(receipt, receiver_anchors, receiver_anchors, alignment)  # index 1
```

By default prepare omits inline retention. The receiver then needs the original import arguments to retrieve a candidate. With retain=True, Transfer stores the encoded signature (1–256 bytes before Base64) in the tenant's manifest. Authorized Transfer readers can fetch it. The adapter keeps raw embeddings and anchors on the client.

The method compares cosine similarities to paired anchors, quantized to one byte per anchor. It picks the nearest signature by squared distance. Ties use the first candidate. The synthetic protocol in research/program/latent-information-v1.json measures exact retrieval against two baselines. Reproduce from the repository root with python -m research.program.latent_information_v1. This task does not establish a performance advantage over transmitting attributes directly.
