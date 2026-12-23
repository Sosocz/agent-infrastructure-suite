"""Local invoice agent. No downloads, remote inference, hidden reasoning or paid APIs."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import time
from contextlib import contextmanager

import httpx

from demos.loopback import local_suite

INVOICES = {"A": [(2, 450), (3, 25)], "B": [(4, 120), (1, 30)], "C": [(2, 210), (2, 30)]}


def inspect_invoice(key, raw, lines):
    """Check the actual artifact. The model never chooses its own verification result."""

    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError
        return dict(pairs)

    try:
        data = json.loads(raw, object_pairs_hook=unique)
        expected = sum(quantity * price for quantity, price in lines)
        if (
            isinstance(data, dict)
            and set(data) == {"id", "total_cents"}
            and data["id"] == key
            and type(data["total_cents"]) is int
            and data["total_cents"] == expected
        ):
            return {
                "item": key,
                "status": "success",
                "format": "json",
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
    except (ValueError, TypeError):
        pass
    return {"item": key, "status": "failed"}


def require_local(model, models):
    if (
        not model
        or "cloud" in model.lower()
        or not any(
            entry.get("name") == model
            and not entry.get("remote_host")
            and not entry.get("remote_model")
            for entry in models
        )
    ):
        raise ValueError("Choose a model already installed locally. Remote models disabled.")


@contextmanager
def ollama():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = f"127.0.0.1:{sock.getsockname()[1]}"
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOME",
            "APPDATA",
            "LOCALAPPDATA",
            "OLLAMA_MODELS",
            "PROGRAMFILES",
            "LD_LIBRARY_PATH",
        }
    }
    env.update(OLLAMA_HOST=host, OLLAMA_NO_CLOUD="1", OLLAMA_KEEP_ALIVE="0")
    proc = subprocess.Popen(
        ["ollama", "serve"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        with httpx.Client(base_url="http://" + host, trust_env=False, timeout=180) as http:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Local Ollama did not start")
                try:
                    models = http.get("/api/tags").raise_for_status().json()["models"]
                    break
                except httpx.ConnectError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Ollama timeout")
            yield http, models
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)


def run(model):
    with ollama() as (http, models):
        require_local(model, models)
        with local_suite() as (manager, agent, observer):
            job = manager.create_job(dict.fromkeys(INVOICES, 1), "Local invoice extraction")["id"]
            manager.create_contract(job, minimum_coverage="1")
            schema = {
                "type": "object",
                "properties": {key: {"type": "integer"} for key in INVOICES},
                "required": list(INVOICES),
                "additionalProperties": False,
            }
            request = {
                "model": model,
                "stream": False,
                "think": False,
                "keep_alive": 0,
                "format": schema,
                "options": {"temperature": 0, "seed": 42, "num_predict": 120, "num_ctx": 2048},
                "messages": [
                    {
                        "role": "user",
                        "content": "Submit invoice totals in cents. Each line is "
                        "[quantity, unit_price_cents]. Multiply then sum per invoice. Return only the "
                        "JSON object mapping invoice id to its integer total. "
                        + json.dumps(INVOICES),
                    }
                ],
            }
            response = http.post("/api/chat", json=request).raise_for_status().json()
            submitted = json.loads(response["message"]["content"])
            if not isinstance(submitted, dict) or not set(submitted) <= INVOICES.keys():
                raise ValueError("Unexpected submission")
            if not submitted:
                raise ValueError("The agent submitted no invoices")
            artifacts = {
                k: json.dumps(
                    {"id": k, "total_cents": v}, sort_keys=True, separators=(",", ":")
                ).encode()
                for k, v in submitted.items()
            }
            agent.record(
                {
                    "job_id": job,
                    "event_id": "submission",
                    "data": {"items": [{"item": k, "status": "success"} for k in artifacts]},
                }
            )
            checks = [inspect_invoice(k, raw, INVOICES[k]) for k, raw in artifacts.items()]
            observer.record({"job_id": job, "event_id": "check", "data": {"items": checks}})
            closed = manager.close_job(job)
            result = {
                "model": model,
                "model_digest": next(m["digest"] for m in models if m["name"] == model),
                "claimed": closed["claimed"],
                "validated": closed["validated"],
                "violations": manager.violations(job)["violations"],
                "replay": manager.replay(job)["matches"],
                "checks": checks,
                "submitted": submitted,
            }
            if not result["replay"] or result["validated"] != sum(
                c["status"] == "success" for c in checks
            ):
                raise RuntimeError("Observer and server disagree")
            return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--model", required=True)
    print(json.dumps(run(cli.parse_args().model), indent=2, sort_keys=True))
