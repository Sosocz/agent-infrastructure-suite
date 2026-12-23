def test_reads_cannot_extend_ttl(api):
    key = api("POST", "knowledge", {"source": "lab", "version": "v1", "ttl_seconds": 60})["id"]
    path = f"knowledge/{key}"
    before = api("GET", path + "/history")
    api("GET", path + "/status?source_version=v2")
    assert before == api("GET", path + "/history")
    api("POST", path + "/invalidate")
    api("POST", path + "/refresh", {"version": "v2"})
    after = api("GET", path + "/history")
    assert after[:1] == before
    assert [entry["action"] for entry in after] == ["created", "invalidated", "refreshed"]
    assert [entry["version"] for entry in after] == ["v1", "v1", "v2"]
    assert api("GET", path + "/status")["usable"]
