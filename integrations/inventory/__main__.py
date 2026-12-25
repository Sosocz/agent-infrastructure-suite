"""Compare the labelled Docker resources of this machine with the leases of one Sync workspace.

    AIS_URL=https://api.example AIS_MANAGER_KEY=ais_... python -m integrations.inventory WORKSPACE [PREFIX]

Prints one line of JSON. Exit 0 when nothing is left behind, 1 when at least one resource outlived its lease or
could not be classified, 2 when no complete inventory could be made. Never removes anything.
"""

import json
import os
import sys

import httpx
from ais_client import APIError, Client

from integrations.inventory import Unreadable, compare


def main(argv):
    if len(argv) not in (1, 2):
        sys.exit(__doc__)
    try:
        with Client(os.environ["AIS_URL"], os.environ.pop("AIS_MANAGER_KEY")) as client:
            report = compare(client, argv[0], **({"prefix": argv[1]} if len(argv) == 2 else {}))
    except KeyError as missing:
        print(json.dumps({"error": f"set {missing.args[0]}"}))
        return 2
    except (httpx.HTTPError, httpx.InvalidURL, OSError):
        print(json.dumps({"error": "AIS cannot be reached: check AIS_URL and AIS_CA_FILE"}))
        return 2
    except (Unreadable, APIError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 2
    print(json.dumps(report))
    return int(any(v in ("orphan_candidate", "unknown") for v in report["resources"].values()))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
