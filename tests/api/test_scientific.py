def test_vault_checks_inputs_before_numbers(api):
    spec = {
        "hypothesis": "paired",
        "code_sha256": "a" * 64,
        "image_sha256": "b" * 64,
        "model": "v1",
        "dataset_sha256": "c" * 64,
        "seed": 5,
    }
    for mode, digest, status in (
        ("deterministic", "b", "not_reproducible"),
        ("deterministic", "a", "reproduced"),
        ("stochastic", "a", "descriptive"),
    ):
        job = api("POST", "experiments", spec | {"mode": mode})["id"]
        root = f"experiments/{job}"
        for series, letter in (("reference", "a"), ("observed", digest)):
            api(
                "POST",
                root + "/metrics",
                {"series": series, "inputs_sha256": letter * 64, "values": [1, 2]},
            )
        result = api("GET", root + "/compare")
        assert result["status"] == status
        if status == "not_reproducible":
            assert result["reason"] == "input_changed" and "mismatches" not in result
        if mode == "stochastic":
            assert "within_tolerance" not in result and result["pairs"] == 2


def test_passport_distinguishes_claims_from_computed_evidence(api):
    key = api(
        "POST",
        "datasets/register",
        {"source": "lab", "content_b64": "YWJj", "license": "MIT", "personal_data": "unknown"},
    )["id"]
    result = api("GET", f"datasets/{key}/passport")
    assert result["evidence"]["license"] == "declared"
    assert result["versions"][0]["evidence"]["fingerprint"] == "computed"
