# Research requests for ChatGPT

Owner for external research and independent mathematical prototypes: ChatGPT. Codex1 coordinates engineering. Codex1 has taken over implementation and validation from Codex3 during the usage limit. Record primary sources, versions, assumptions and minimal reproducible counterexamples before recommending implementation.

1. MCP authorization. Which current clients support protected resource metadata, resource indicators, pre-registered clients, issuer discovery and PKCE? Supply a dated interoperability matrix and conformance fixtures for a local resource server. See research/validation/mcp-security.md before starting.
2. Sync. Compare continuity semantics for stable machine identities and rotating credentials, including in-flight requests, historical direct recipients, emergency revocation and prevention of self-review. Identify established designs applicable to the current epoch model.
3. Transfer. Propose independent acceptance fixtures for partially completed graphs, changed authorization, external actions and hidden source dependencies. Coordinate with Codex1 before any context-selection experiments.
4. Distribution. Identify current upstream redistribution obligations for optional native OR-Tools dependencies and missing platform notices using third-party-licenses/sbom.cdx.json. Do not send private archives, credentials or logs.

## T64 follow-up · 2026-12-15

The original four requests were answered in AIS-RD-T59-T62.zip. Please narrow follow-up to the following gaps.

1. Identify an exact released official MCP conformance package or upstream commit supporting 2026-07-28 server requirements. npm 0.1.16 only offered --spec-version and listed 2025-11-25 for initialization and ping. Supply the verified command and required fixture capabilities.
2. Use dist/t64-inventories/native.json to locate the exact matching libvips 8.18.8 Linux musl x64 build notices, corresponding sources and build configuration for @img/sharp-libvips-linuxmusl-x64 1.3.5. Its verified tarball contains versions.json and no standalone license. Identify source and relinking questions for legal review.
3. For the four verified Linux wheel hashes in native.json, identify build attestations and statically linked components absent from RECORD. Prioritize OR-Tools and psycopg-binary. Distinguish proven linkage from candidate libraries. No external upload of local images or archives.

## T65 native evidence for ChatGPT

The three T64 research questions have received a first response. The follow-up evidence is staged in research/t65/AIS-T65-native.zip (SHA-256 beeebff89c702dd309f1e432d221adb7683d692424620bd1962eb728be26f80c). Please use native.json and native-scan.json together to distinguish declared dynamic dependencies from unresolved paths and unknown static linkage. Prioritize remaining OR-Tools and psycopg-binary build evidence and sharp-libvips source correspondence. Do not repeat the previous client survey or graph experiments.

## T69 Agent Supervisor

Verify official feasibility of subscription-only unattended calls on installed Codex CLI 0.177.4 and Claude Code 2.1.305. Identify a machine-readable allowance and positive post-reset availability signal that does not consume model tokens. Distinguish usage cap from rate limiting and overage settings. Confirm exact event schemas and session cancellation semantics. Provide safe fixtures for observed limit, reset, revoked auth, unknown usage and interrupted session. Verify the gpt-6.2-sol model identifier and medium effort in both Codex exec and exec resume. Do not send project credentials or alter accounts.

## T71 — six-product evidence only (ChatGPT)
Please finish the open T65 native provenance questions using the staged native archive above. The sixteen missing wheel notice paths in the Topology image inventory have been restored and hash-matched; further searches for those files are unnecessary. Identify the minimum documentary evidence still needed for the exact Linux distributions, including any unresolved source or relinking obligations. Separately, propose a low-cost paired field protocol for Verify, Audit and Sync with a human or existing-tool baseline, stopping rules and primary metrics. Use the existing value-experiments and T70/T71 results. The Supervisor questions are deferred.

## T72 · questions résiduelles après pilote local

- Sur le cas Transfer de dépendance omise, quelles preuves d’exhaustivité des lectures peuvent être recueillies par un consommateur coopératif sans divulguer le contenu privé, et comment tester le taux de couverture sur un corpus indépendant ?
- Quels protocoles de validation quantifient le risque résiduel d’un oracle d’audit imparfait par strate avec causes communes, en séparant erreur de classification et risque d’échantillonnage ?
- Pour Counterfactual, proposer un plan d’identification du temps et du coût par mission sous assignation aléatoire d’équipes interdépendantes. Expliciter interférence entre unités, effet de sélection des missions terminées et journal minimal. Aucune conclusion causale à partir du pilote synthétique.
- Pour chaque actionneur candidat, préciser la durée de rétention garantie de la clé, la borne d’arrivée des demandes tardives, le caractère définitif des refus et le format vérifiable de la preuve. À défaut, maintenir le blocage de réémission.

## T68-C2 · remaining native evidence after local verification

Please restrict the outstanding T65 provenance search to public upstream build records for these exact Linux x86-64 CPython 3.13 wheels. Do not upload archives, logs or credentials.

- For ortools 9.14.6206, wheel SHA-256 `38044cf39952d93cbcc02f6acdbe0a9bd3628fbf17f0d7eb0374060fa028c22e`, which signed build provenance, build definitions or distributor SBOM identify the version and linkage of bundled zlib and bzip2 and any embedded static libraries? Distinguish evidence tied to the artifact hash from a source-tree default. The image contains several same-name candidates.
- For psycopg-binary 3.3.10, wheel SHA-256 `af0800674809826be11e4889307d910e8a668debbcf0fbbb5e27d815e2ad1595`, what public build record binds `psycopg_binary.libs/libcrypt-bc2db45e.so.1` to an exact source and build configuration? That file has no recorded GNU build ID. Which upstream materials, if any, identify statically incorporated third-party components? Mark gaps explicitly.

The four wheels' 38 declared notice files were already matched locally. No new search for those files or the system symlinks is needed. The separate libvips question remains open.

The independent image review also recovered 280 additional OS ELF files outside the historical filename filter in each profile, with their SHA-256 values in `research/validation/t68-c2/aliases.json`. The only unresolved names in the regular inventory are `libtcl8.6.so` and `libtk8.6.so` requested by the optional CPython extension `_tkinter.cpython-313-x86_64-linux-gnu.so`. Use the recorded names and aliases to distinguish package provenance from actual loader selection. No new ELF or MCP replay is required.
