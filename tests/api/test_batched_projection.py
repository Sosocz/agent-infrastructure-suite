"""Lists read the mission journal once per page and say exactly what single reads say."""

from uuid import uuid4

from sqlalchemy import event


def missions(api, count):
    for n in range(count):
        job = api("POST", "jobs", {"name": f"m{n}", "items": {"a": 1, "b": 2}})["id"]
        for item in ("a", "b")[: n % 3]:
            data = {
                "items": [{"item": item, "status": "success", "sha256": "a" * 64}],
                "charges": [
                    {
                        "charge_id": uuid4().hex,
                        "category": "model",
                        "model": f"model-{n % 2}",
                        "amount_micros": n + 1,
                        "attempt": "1",
                        "outcome": "success",
                        "basis": "billed",
                    }
                ],
            }
            api(
                "POST",
                "events",
                {"job_id": job, "event_id": uuid4().hex, "data": data},
                role="observer",
            )
        if n % 4 == 0:
            api("POST", f"jobs/{job}/close")


def statements(engine, action):
    seen = []

    def note(conn, cursor, statement, *rest):
        if "FROM events" in statement:
            seen.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        return action(), len(seen)
    finally:
        event.remove(engine, "before_cursor_execute", note)


def test_list_equals_single_reads_with_one_journal_query(api, db):
    missions(api, 12)
    listed, queries = statements(db, lambda: api("GET", "jobs?limit=100"))
    assert len(listed) == 12 and queries == 1
    for row in listed:
        single = api("GET", f"coverage/jobs/{row['id']}")
        assert {k: single[k] for k in row} == row


def test_comparison_reads_the_journal_once_per_500_missions(api, db):
    missions(api, 9)
    report, queries = statements(db, lambda: api("GET", "economics/compare"))
    expected = {}
    for n in range(9):
        if n % 3:
            name = f"model-{n % 2}"
            expected[name] = expected.get(name, 0) + (n + 1) * (n % 3)
    assert report["by_model"] == expected and queries == 1
