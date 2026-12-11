# Tools covered by aas-interop

Status as of 2026-10-27. Re-check versions before an engagement (`pip index versions <name>`; BaSyx 2.x needs
Python >= 3.11). Everything runs locally and offline; no client file is ever uploaded.

| Tool | Version tested | Metamodel | Formats | How it is driven | Notes |
|---|---|---|---|---|---|
| aas-core3.0 (Python) | 1.1.4 | 3.0 | JSON, XML (no AASX) | `jsonization` / `xmlization` read + write | Generated from aas-core-meta; the 3.0 oracle |
| aas-core3.1 (Python) | 1.0.0 | 3.1 | JSON, XML (no AASX) | same | The 3.1 oracle; reads every output of every tool |
| Eclipse BaSyx Python SDK | 1.2.1 | 3.0 (XML namespace `https://admin-shell.io/aas/3/0`) | JSON, XML, AASX | `scripts/basyx_rt.py` in `.venv-basyx1`: `read_aas_json_file` / `read_aas_xml_file` / `AASXReader.read_into`, then the matching writer; AASX via `write_all_aas_objects` | Accepts only the non-www relationship IRIs; reads 3.1 JSON (no namespace) |
| Eclipse BaSyx Python SDK | 2.2.0 | 3.1 (`https://admin-shell.io/aas/3/1`) | JSON, XML, AASX | same, in `.venv` | Follows the deprecated www aasx-origin relationship with a warning but then finds no aas-spec part; classifies spec parts by content type (`text/xml`, `application/xml`, `text/json`, `application/json`, or none with a matching extension) |
| aas-test-engines | 1.0.3 | 3.0.1 | JSON, XML, AASX (check only) | `aas_test_engines.file.check_*` | Authoritative for 3.0, advisory for 3.1 JSON, n/a for 3.1 XML/AASX (namespace) |
| Eclipse BaSyx Java AAS Environment | automated when a server answers at `$AAS_INTEROP_BASYX_URL` (default http://localhost:8081) | 3.0 / 3.1 per image (2.0.0-SNAPSHOT exercised 2026-10-28) | JSON, XML and AASX upload; AASX serialization | Docker | `--tools basyx-java-server`; start/stop below |
| AASX Package Explorer | not run | per release | AASX | Windows GUI | See the manual procedure below |

## Defaults the comparator treats as "not a loss" (aas-core-meta v3.1)
- `Submodel.kind`: "Default: Modelling_kind.Instance" (aas-core-meta-v3_1.py, Has_kind).
- `Qualifier.kind`: "Default: Qualifier_kind.Concept_qualifier".
- `Submodel_element_list.order_relevant`: "Default: True".
- `Extension.value_type`: "Default: Data_type_def_XSD.String".

## Eclipse BaSyx Java AAS Environment (Docker, automated leg)
Only when Docker is available without admin rights and the machine has room (the image starts a JVM; stop it
afterwards). The skill never starts, pulls or stops a container itself.
1. `docker run --rm -d --name aas-interop-basyx -p 8081:8081 eclipsebasyx/aas-environment:<tag>`; record the tag and
   the image id (`docker image inspect`). A SNAPSHOT tag is not a release: say so in the report.
2. Validate the endpoints against the image's OpenAPI before the first use:
   `curl -s http://localhost:8081/v3/api-docs` must list `/upload`, `/serialization`, `/shells`, `/submodels`,
   `/concept-descriptions` (the adapter checks this and reports the tool unavailable otherwise).
3. `AAS_INTEROP_BASYX_VERSION="<tag> (image <id>)" python -m aasinterop.run --pack --input <client files> --tools basyx-java-server --out-dir <dir>`.
   Per document the adapter empties the server, `POST /upload` (multipart field `file`), lists `/shells` and
   `/submodels`, `GET /serialization?aasIds=<base64url>&submodelIds=<base64url>&includeConceptDescriptions=true`
   with `Accept: application/asset-administration-shell-package+xml`, and compares the package with the input. A
   failed upload is "rejected", with the exception the server logged (`docker logs`, container name
   `$AAS_INTEROP_BASYX_CONTAINER`, default aas-interop-basyx); an upload that leaves the server empty is "rejected".
4. `docker stop aas-interop-basyx`. Never leave the container running.

Observed with 2.0.0-SNAPSHOT (image 88fc71ccc607, built 2026-04-27): the upload refuses a spec part declared
`application/asset-administration-shell-package+xml` ("The following content type is not supported") and a package
with two aas-spec parts ("More than one 'aasx-spec' document"); it reads the deprecated www relationship namespace.
Every package it serialises marks the aasx-origin and aas-spec relationships `TargetMode="External"`, so strict OPC
readers (this comparator) find no AAS part: the matrix shows invalid-output. For the analyst only, re-reading those
packages with the attribute removed shows the content-level changes (unreferenced concept descriptions dropped, File
and thumbnail paths renamed, `orderRelevant=false` added to lists, Entity specificAssetIds lost, extensions and
embedded data specifications written unreadably); report them as one tool limitation (`tool_limitations` annotation).

## Manual procedure: AASX Package Explorer
1. On Windows, current release from the Eclipse AASX Package Explorer GitHub releases; record the version.
2. File > Open each pack `.aasx` (3.0 and 3.1 as the release supports) and each client package; an error dialog or
   log entry on open is a rejection (copy the text).
3. File > Save as a new `.aasx` without edits.
4. Back on the audit machine: `python -m aasinterop.run --compare-only <input> <saved>` per file; collect statuses into
   the matrix column by hand or add the saved files as a client-tool run.
