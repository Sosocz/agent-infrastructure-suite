from uuid import uuid4

from sqlalchemy import text

from tests.api.test_analysis import MODEL


def test_solver_admission(api, db, monkeypatch):
    from backend.modules import analysis

    monkeypatch.setattr(analysis, "solve", lambda **kw: {"status": "unknown"})
    org = uuid4().hex

    def solve(rid, code=200):
        return api(
            "POST",
            "topology/solve",
            MODEL | {"request_id": rid},
            tenant=org,
            modules=("topology",),
            code=code,
        )

    saved = solve("first")
    for names, error in [
        (["org:" + org], "topology_org_busy"),
        (["slot:0", "slot:1"], "topology_busy"),
    ]:
        with db.begin() as conn:
            for name in names:
                conn.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:n,0))"),
                    {"n": "ais:topology:v1:" + name},
                )
            assert solve("first") == saved
            assert solve("second", 429)["detail"] == error
    assert solve("second")["result"]["status"] == "unknown"
