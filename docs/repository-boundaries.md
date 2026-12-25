# Repository boundaries

The owner made this repository public on 25 December 2026, history included. Public means readable: the terms in
`LICENSE.md` still reserve all rights, so nobody may reuse the code until a licence is chosen. The classes below
still decide what each delivery contains.

One repository, four audiences. `scripts/boundaries.py` gives every tracked file a class, and
`tests/independent/test_boundaries.py` fails when a client file imports the server or when an archive carries
a file of the wrong class.

| Class | Content | Who receives it | Terms today |
|---|---|---|---|
| core | `backend/`, `infrastructure/`, server images, operator tools | The owner, or a contracted self-hosted customer | Proprietary |
| portal | `apps/dashboard/` | Nobody: it is a running site | Proprietary |
| client | `sdk/`, MCP server, OAuth, Transfer and Verify observers | Every customer | All rights reserved until a licence is chosen |
| guide | `docs/`, `schemas/`, third-party notices, dependency locks | Goes with each delivery | Same as the delivery |
| internal | `research/`, `coord/`, `tests/`, `quality/`, `scripts/` | Nobody | Not delivered |

List them with `python -m scripts.boundaries` or `python -m scripts.boundaries client`.

## What already separates them

- The client talks to the server through HTTP only. No client file imports `backend`, even inside a function.
- `python -m scripts.distribution OUTPUT` builds two archives from explicit lists: client and server.
- `python -m scripts.source_archive` builds the internal source archive, portal included.

## If the client becomes its own repository

1. The owner chooses its licence. A permissive one (Apache-2.0 or MIT) is usual for an SDK; the server stays
   proprietary either way. This is a business decision and has not been made.
2. Export the files listed by `python -m scripts.boundaries client` with `schemas/openapi.json` and the notices.
3. Keep this repository as the source, and publish exports. Two sources would drift.
4. This history also holds the server, research and coordination journals. The owner accepted that when opening
   it: a client repository made for customers should still start from the exported files only.

## Dependency licences

- Python: MIT, BSD, Apache-2.0, PSF-2.0. `psycopg` is LGPL-3.0 and is used as an unmodified library;
  `certifi` is MPL-2.0. All packages come from PyPI and are pinned by hash in `uv.lock`.
- Node: MIT, Apache-2.0, ISC, BSD. `lightningcss` (MPL-2.0) is a build tool. `sharp` ships libvips under
  LGPL-3.0 as an optional part of Next.js. `caniuse-lite` data is CC-BY-4.0.
- No GPL, AGPL, SSPL or BUSL component is locked.
- `psycopg` and libvips carry LGPL duties (notices, replaceable library) when an image is given to a customer.
