"""Check a trusted CSV against a read-only snapshot. Emits ais_record_event arguments."""

import argparse
import csv
import io
import json
import os
import re
import stat
from hashlib import sha256
from pathlib import Path

MAX_MANIFEST = 2 * 1024**2
MAX_FILE = 16 * 1024**2
MAX_TOTAL = 512 * 1024**2
HEX = re.compile("[0-9a-f]{64}")
ITEM = re.compile("[a-z0-9_-]{1,128}")
DEVICE = re.compile("con|prn|aux|nul|(?:com|lpt)[0-9]")


def _read(path, limit):
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
        raise ValueError("unsafe_or_oversized_input")
    with path.open("rb") as stream:
        current = os.fstat(stream.fileno())
        if not os.path.samestat(before, current) or current.st_nlink != 1:
            raise ValueError("input_changed")
        data = stream.read(limit + 1)
        end = os.fstat(stream.fileno())
        if len(data) != before.st_size or before.st_mtime_ns != end.st_mtime_ns:
            raise ValueError("snapshot_changed")
        return data


def check(job, root, manifest, pinned):
    if not re.fullmatch("[a-zA-Z0-9_-]{1,128}", job):
        raise ValueError("invalid_job")
    if len(manifest) > MAX_MANIFEST or sha256(manifest).hexdigest() != pinned:
        raise ValueError("manifest_changed")
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise ValueError("snapshot_required")
    rows = csv.reader(io.StringIO(manifest.decode("utf-8"), newline=""), strict=True)
    if next(rows, None) != ["item", "sha256"]:
        raise ValueError("invalid_header")
    expected = {}
    for item, digest in rows:
        if (
            not ITEM.fullmatch(item)
            or DEVICE.fullmatch(item)
            or not HEX.fullmatch(digest)
            or item in expected
            or len(expected) >= 10000
        ):
            raise ValueError("invalid_entry")
        expected[item] = digest
    if not expected:
        raise ValueError("empty_manifest")
    proofs = []
    remaining = MAX_TOTAL
    for item, digest in expected.items():
        try:
            content = _read(root / (item + ".bin"), min(remaining, MAX_FILE))
        except FileNotFoundError:
            proofs.append({"item": item, "status": "skipped"})
            continue
        remaining -= len(content)
        actual = sha256(content).hexdigest()
        proofs.append(
            {
                "item": item,
                "status": "success" if actual == digest else "failed",
                "sha256": actual,
                "format": "binary",
            }
        )
    # Same policy/job has a stable retry ID. A changed output requires a new job.
    return {"event": {"job_id": job, "event_id": "file-v1-" + pinned, "data": {"items": proofs}}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("job")
    cli.add_argument("root", type=Path)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("manifest_sha256")
    args = cli.parse_args()
    try:
        result = check(
            args.job, args.root, _read(args.manifest, MAX_MANIFEST), args.manifest_sha256
        )
    except (ValueError, OSError, csv.Error):
        cli.error("Invalid or changed reference, unsafe input or unavailable snapshot")
    print(json.dumps(result, separators=(",", ":")))
