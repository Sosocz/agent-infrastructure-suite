import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ais_client.signal import SignalFollower

from tests.api.test_t75_restart import server  # noqa:F401
from tests.api.test_t75_signal import CLAIMS, fact, setup_feed, team  # noqa:F401


def test_concurrent_followers_share_checkpoint(team, tmp_path, monkeypatch):  # noqa:F811
    keys, _ = team
    feed = setup_feed(keys)
    client = keys["consumer"][1]
    path = tmp_path / "concurrent.json"
    SignalFollower(client, feed, CLAIMS, path).sync()
    keys["pub"][1].signal.publish(feed, fact("s2", "stock", "v2", False, "v1", True))
    recheck = client.signal.recheck
    active = peak = 0
    mutex = threading.Lock()
    gate = threading.Barrier(2)

    def observe(*args, **kwargs):
        nonlocal active, peak
        with mutex:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(0.05)
            return recheck(*args, **kwargs)
        finally:
            with mutex:
                active -= 1

    monkeypatch.setattr(client.signal, "recheck", observe)

    def consume(_):
        gate.wait(timeout=10)
        return SignalFollower(client, feed, CLAIMS, path).sync()

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(consume, range(2)))
    assert peak == 1
    assert all(r["conclusions"]["buy"] == "contradicted" for r in results)
    assert all(r["revisions"] == 1 for r in results)
    assert len(SignalFollower(client, feed, CLAIMS, path).load()["revisions"]) == 1


def test_process_death_releases_checkpoint_lock(team, tmp_path):  # noqa:F811
    keys, _ = team
    feed = setup_feed(keys)
    path = tmp_path / "crash.json"
    program = """
import os,sys
with open(sys.argv[1], 'a+b') as handle:
 if os.name == 'nt':
  import msvcrt
  msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
 else:
  import fcntl
  fcntl.flock(handle, fcntl.LOCK_EX)
 print('locked', flush=True)
 sys.stdin.read()
"""
    child = subprocess.Popen(
        [sys.executable, "-u", "-c", program, str(path) + ".lock"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "locked"
    finally:
        child.terminate()
        child.wait(timeout=10)
    result = SignalFollower(keys["consumer"][1], feed, CLAIMS, path).sync()
    assert result["conclusions"]["buy"] == "supported"


def test_two_processes_serialize_http_rechecks(team, server, tmp_path):  # noqa:F811
    keys, _ = team
    feed = setup_feed(keys)
    path = tmp_path / "processes.json"
    SignalFollower(keys["consumer"][1], feed, CLAIMS, path).sync()
    program = """
import json,sys,time
from ais_client import Client
from ais_client.signal import SignalFollower
data=json.loads(sys.stdin.readline())
with Client(data['url'],data['key']) as client:
 original=client.signal.recheck
 interval=[]
 def recheck(*args,**kwargs):
  interval.append(time.monotonic_ns())
  time.sleep(0.1)
  result=original(*args,**kwargs)
  interval.append(time.monotonic_ns())
  return result
 client.signal.recheck=recheck
 print('ready',flush=True)
 sys.stdin.readline()
 result=SignalFollower(client,data['feed'],data['claims'],data['state']).sync()
 print(json.dumps({'interval':interval,'conclusions':result['conclusions']}),flush=True)
"""
    data = {
        "url": f"http://127.0.0.1:{server.port}",
        "key": keys["consumer"][1]._http.headers["X-API-Key"],
        "feed": feed,
        "claims": CLAIMS,
        "state": str(path),
    }
    children = []
    try:
        for _ in range(2):
            child = subprocess.Popen(
                [sys.executable, "-u", "-c", program],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                env=os.environ
                | {
                    "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "sdk" / "python")
                    + os.pathsep
                    + os.environ.get("PYTHONPATH", ""),
                },
            )
            children.append(child)
            child.stdin.write(json.dumps(data) + "\n")
            child.stdin.flush()
        for child in children:
            assert child.stdout.readline().strip() == "ready"
        for child in children:
            child.stdin.write("\n")
            child.stdin.flush()
        outputs = []
        for child in children:
            output, _ = child.communicate(timeout=30)
            assert child.returncode == 0
            outputs.append(json.loads(output))
        intervals = sorted(row["interval"] for row in outputs)
        assert intervals[0][1] <= intervals[1][0]
        assert all(row["conclusions"]["buy"] == "supported" for row in outputs)
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)


def test_distinct_checkpoint_extensions_do_not_share_temporary_state(tmp_path, monkeypatch):
    from ais_client import signal

    followers = [
        SignalFollower(None, feed, CLAIMS, tmp_path / name)
        for feed, name in (("one", "state.json"), ("two", "state.data"))
    ]
    replace = signal.os.replace
    gate = threading.Barrier(2)

    def publish(source, destination):
        gate.wait(timeout=10)
        replace(source, destination)

    monkeypatch.setattr(signal.os, "replace", publish)

    def save(follower):
        follower.save({"feed": follower.feed, "applied": 1})

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(save, followers))
    assert [f.load()["feed"] for f in followers] == ["one", "two"]
