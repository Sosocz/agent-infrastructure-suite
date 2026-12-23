"""Inventory and scan explicitly selected local images; retain every scanner finding."""

import argparse
import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from scripts.target_inventory import image_inventory


def run(args):
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True
    ).strip()
    if (
        os.getenv("DOCKER_HOST")
        or os.getenv("DOCKER_CONTEXT")
        or not endpoint.startswith(("npipe:////./pipe/", "unix:///"))
    ):
        raise ValueError("Use a local Docker context")
    args.output.mkdir(parents=True, exist_ok=False)
    notices = args.output / "notice-input"
    notices.mkdir()
    mapping = {}
    env = dict(os.environ, SYFT_CHECK_FOR_APP_UPDATE="false", GRYPE_CHECK_FOR_APP_UPDATE="false")
    for pair in args.images:
        profile, tag = pair.split("=", 1)
        if not profile.isidentifier():
            raise ValueError("Invalid image profile")
        # A local inspect fails before any scan if the image is absent.
        image = subprocess.check_output(
            ["docker", "image", "inspect", tag, "--format", "{{.Id}}"], text=True
        ).strip()
        prefix = args.output / profile
        image_inventory(image, prefix)
        evidence = json.loads(prefix.with_suffix(".evidence.json").read_text(encoding="utf-8"))
        if evidence["image"] != image:
            raise ValueError("Image changed")
        with ZipFile(prefix.with_suffix(".notices.zip")) as archive:
            for path, digest in evidence["notice_sha256"].items():
                raw = archive.read(digest + ".txt")
                if sha256(raw).hexdigest() != digest:
                    raise ValueError("Notice integrity mismatch")
                (notices / (digest + ".txt")).write_bytes(raw)
                mapping.setdefault(digest, []).append(profile + ":" + path)
        syft = prefix.with_suffix(".syft.json")
        subprocess.run(
            [
                str(args.syft),
                "scan",
                "docker:" + image,
                "-o",
                "syft-json=" + str(syft),
                "-o",
                "spdx-json=" + str(prefix.with_suffix(".spdx.json")),
            ],
            env=env,
            check=True,
            timeout=180,
        )
        subprocess.run(
            [
                str(args.trivy),
                "image",
                "--image-src",
                "docker",
                "--scanners",
                "vuln,license",
                "--format",
                "json",
                "--output",
                str(prefix.with_suffix(".trivy.json")),
                image,
            ],
            env=env,
            check=True,
            timeout=300,
        )
        subprocess.run(
            [
                str(args.grype),
                "sbom:" + str(syft),
                "-o",
                "json",
                "--file",
                str(prefix.with_suffix(".grype.json")),
            ],
            env=env,
            check=True,
            timeout=300,
        )
    (args.output / "notice-path-map.json").write_text(
        json.dumps(mapping, indent=2) + "\n", encoding="utf-8"
    )
    subprocess.run(
        [
            str(args.scancode),
            "--license",
            "--copyright",
            "--license-text",
            "--info",
            "--processes",
            "4",
            "--json-pp",
            str(args.output / "scancode.json"),
            str(notices),
        ],
        env=env,
        check=True,
        timeout=600,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("images", nargs="+", help="profile=local-image-tag")
    for name in ("syft", "trivy", "grype", "scancode"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
