# Releases

The archives stay in `dist/`, outside Git. This folder records what they must contain.

- `SHA256SUMS`: digest of every file of the FINAL, QUALIF and PILOTE deliveries. Check from `dist/`:
  `sha256sum -c ../releases/SHA256SUMS`.
- `AIS-PILOTE-20261223-source.SHA256SUMS`: digest of each source file of the stable pilot. It is also the
  `SHA256SUMS` found inside `ais-source-with-portal.zip`.

The tag `AIS-PILOTE-20261223` points to a commit whose tree equals `ais-source-with-portal.zip` byte for byte.
The client and server archives add generated notices and documentation to the same sources, so they are not
part of that tree.

`dist/` exists on one disk only. A copy on another disk is recommended.
