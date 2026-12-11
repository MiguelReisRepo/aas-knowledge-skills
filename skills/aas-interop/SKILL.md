---
name: aas-interop
description: Interoperability assessment of Asset Administration Shell files and tools — what widely used AAS tools (aas-core reference SDKs, Eclipse BaSyx Python SDK, the IDTA aas-test-engines, and the client's own tool through its import and export path) accept, reject or silently lose when a client's AAS files pass through them. Ships a reproducible INTEROP TEST PACK (one small conformant document per tricky feature: all 13 SubmodelElement types, nested collections and lists, multi-language texts, Range, Blob, File with a supplementary part, ModelReference chains, Entity statements, qualifiers, extensions, IEC 61360 data specifications with value lists, ConceptDescriptions, several shells, AASX package variants; AAS 3.0 and 3.1; JSON, XML and AASX), a semantic comparator on the independent aas-core oracle, a feature x tool compatibility MATRIX (JSON + report section) and findings in the service-report format (location, reproduction, fix, acceptance criteria, effort). Use when a client asks "will our passports open in BaSyx / AASX Package Explorer", "what does our editor lose on import", "interop test", "round-trip loss", "compatibility matrix", or before promising partners that AAS files can be exchanged.
---

# aas-interop

Files and tools in, a compatibility matrix and findings out. Every lossy or rejected result is re-checked and
attributed: the client's file, the client's tool, or the third-party tool, and each finding says which side must
change. A tool that cannot run here is NOT VERIFIED, never "compatible". Nothing is uploaded anywhere.

## Run

```
node scripts/interop.mjs [<client file or folder> ...] --client "<name>" --out <dir outside this repo> \
     [--client-tool <key> "<name>" <version> "<adapter command>"] [--annotations <root-causes.json>] \
     [--no-pack] [--tools key1,key2] [--rate 110 --currency EUR | --config c.json] [--no-pdf] [--channel chrome] [--hide-effort]
```
Writes `results.json` (every run: status, differences, tool messages), `matrix.json`, `findings.json` (validated by
service-report), `report.html` (with the matrix section, `render.mjs --matrix`), `report.pdf`, `summary.html` + `summary.pdf`
(plain-language client summary, service-report `render-summary.mjs`; `--hide-effort` applies to both), `shots/` and `runs/`
(each tool's output, for the client to inspect). PDF inside the browser slot: `AAS_INTEROP_BROWSER_WRAPPER="<with_slot.sh> 3 aas-interop 5"`.

Engine only: `cd scripts && ../../aas-audit/.venv/bin/python -m aasinterop.run --pack [--input f] --out-dir d`, then
`python -m aasinterop.emit --results d/results.json --matrix d/matrix.json --client X --date D --out d/findings.json`.
Manual tools (Package Explorer, a server you run yourself): `python -m aasinterop.run --compare-only <input> <saved output>`
classifies a file the tool saved exactly like the automated legs.

Setup once (local, gitignored; nothing system-wide): BaSyx needs Python >= 3.11 for 2.x:
`uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python basyx-python-sdk==2.2.0` and
`uv venv .venv-basyx1 --python 3.12 && uv pip install --python .venv-basyx1/bin/python basyx-python-sdk==1.2.1`.
The engine itself runs in aas-audit's `.venv` (aas-core3.0, aas-core3.1, aas-test-engines, lxml).

## Tools (references/tools.md has versions, metamodel support and manual procedures)

| Key | Tool | Kind | Role |
|---|---|---|---|
| `aas-core-3-0`, `aas-core-3-1` | aas-core3.0 1.1.4 / aas-core3.1 1.0.0 (Python), XML + JSON, no AASX | round trip | oracle (also reads every output) |
| `basyx-python-1` | Eclipse BaSyx Python SDK 1.2.1: metamodel 3.0 (XML namespace aas/3/0) | round trip | advisory |
| `basyx-python-2` | Eclipse BaSyx Python SDK 2.2.0: metamodel 3.1 (aas/3/1) | round trip | advisory |
| `aas-test-engines` | IDTA aas-test-engines 1.0.3: 3.0 only (3.1 XML is n/a) | check only | advisory |
| `basyx-java-server` | Eclipse BaSyx Java AAS Environment over HTTP (upload, list, serialization), when a server answers at `$AAS_INTEROP_BASYX_URL`; otherwise UNVERIFIED with the reason. The container is started and stopped by the analyst (references/tools.md) | roundtrip | advisory |
| `aasx-package-explorer` | Windows desktop (WPF), no headless CLI on macOS: always UNVERIFIED; manual procedure in the finding | manual | advisory |
| `--client-tool` | The client's tool through an adapter command (contract below) | round trip | client (never the judge) |

BaSyx runs in default failsafe mode, as an application gets it: what it cannot read is logged and skipped, so "reported
success but read nothing" is classified as rejected. AASX is written with `write_all_aas_objects` (every object).

### Client tool adapter contract
`<cmd> --in <file> --out-dir <dir>` writes `<dir>/result.json`:
`{opened, import_valid, import_messages[], export_blocked, export_messages[], outputs:[{path, format}], notes[], tool:{name, version}}`.
The adapter runs the client's OWN import and export code (for a web app: its modules from a read-only copy of the
source, e.g. through jiti; a desktop tool: its CLI). It lives in the client folder, never in this repository.
`import_valid: false` on a pack document is a false alarm (the pack is conformant).

## Test pack (pack/, committed, byte-reproducible)
`python -m aasinterop.pack` regenerates it; `pack/manifest.json` lists every file with feature, revision, format,
sha256, spec parts, supplementary parts. 25 features (22 documents x 3.0/3.1 x JSON/XML/AASX, plus 3 AASX-only
package variants: JSON spec part, XML+JSON spec parts, deprecated www relationship IRIs) = 138 files. Every
document is generated from a JSON model through aas-core and verified with it; aas-audit reports 0 invalid and
0 unverified file checks on the whole pack. A partner can run the pack through any tool by hand and compare with
`--compare-only`.

## Comparator (scripts/aasinterop/canon.py)
Input and output are read with aas-core of their revision (XML: anchored root namespace; JSON: hint, then 3.1, then 3.0)
and compared as canonical JSON. Unordered lists are keyed by identity (identifiables by id, elements by idShort,
language strings by language, qualifiers by type, extensions and specificAssetIds by name, data specifications by
IRI, value-reference pairs by value, operation variables by idShort); SubmodelElementList items stay positional
(a pure reordering is one "item order" difference). Not losses: equal values written differently (xs:double
1.0 vs 1, xs:dateTime Z vs +00:00, boolean 1 vs true), metamodel defaults written or omitted (aas-core-meta 3.1:
Submodel.kind Instance, SubmodelElementList.orderRelevant true, Qualifier.kind ConceptQualifier, Extension.valueType
xs:string), empty objects/lists added. Each difference gets a feature (by where it sits: data specification,
extension, qualifier, ConceptDescription, multi-language text, element type; a whole element lost inside an Entity,
collection, list, relationship or operation counts for the container) and a kind (missing / added / changed /
normalised). AASX: supplementary parts and the thumbnail must survive byte for byte (a renamed path with the same
bytes is normalised). Output that the oracle cannot read or that fails aas-core verification (while the input
passed) is "invalid output".

## Statuses and the matrix
preserved, normalised (shown "Preserved*"), accepted (check-only), lossy, invalid-output, rejected, n/a (a revision
or format the tool does not implement: declared per tool AND confirmed by the baseline document of that
revision/format), unverified. A matrix cell is the worst status over all revisions and formats of that feature's
documents, plus differences attributed to the feature in other documents; it lists the variants concerned.

## Findings (scripts/aasinterop/emit.py)
1. Client tool on the pack and on the client's files: differences grouped by feature and kind (lost / altered),
   run-level problems (invalid output, rejected), false alarms. INVALID by reproduction (pack file, adapter, compare
   command, expected, actual), with what was observed on the client's own files.
2. Third-party tools on the client's files: rejected / lossy / invalid output, with the side that must change.
3. Third-party limitations from the matrix on features the client's files use, filtered to the client's revisions:
   VALID (advisory), the tool must change, the client gets the workaround.
4. Tools that could not run: UNVERIFIED, priced as the investigation, with the manual procedure.
Annotations (`--annotations`, a JSON in the CLIENT folder) add what the engine cannot know: root cause, code location,
precise fix, acceptance criteria, severity and effort. Rules match differences (tool, feature, kind, part, path
regex) or runs (statuses, reason regex, verdict); a run rule can `merge_into` a difference group or be
`non_claiming`; `suppress_limitations` removes matrix limitations a third-party finding already covers; `limitations`
annotate matrix cells. Unannotated differences still become generic findings.

## Acceptance criteria (every finding, every severity)
`recommendation` holds only the fix; how a third-party team proves the fix is the separate field
`acceptance_criteria`: a list of `{check, method, expected, command?}` (method test | command | validator | schema |
manual | review; `command` required for method command), as the service-report schema defines it. Never "verify it
works": each criterion names the pack files, the command and the observable result (a printed line, a count, an
exit code, a matrix cell status).
- Engine criteria: client-tool groups get, last, the auditor re-run (`aasinterop.run` over exactly the finding's pack
  files and client files with the client adapter, then a one-line filter that prints `"<K> runs; 0 differences;
  0 rejected"`, or `"<K> runs; []"` for invalid-output / rejection / false-alarm groups); generic groups add the
  matrix row check and the regression test; a generic invalid-output group adds aas-core verification and xmllint
  with the official AAS.xsd of each exported spec part; third-party groups re-run the tool on the corrected files;
  matrix limitations re-check the cell after a tool upgrade plus published partner guidance; untested tools get the
  `--compare-only` loop and the filled matrix column. A group can set `"rerun": false` when its fix has two valid
  outcomes the re-run cannot tell apart.
- Annotation criteria (`acceptance` in groups, third_party and limitations of the client's annotations): objects
  `{check, method, expected, command?}` naming the exact files, the action, the command and the observable result.
  Refused at emit: plain strings (they produced fragments such as "Open pack/x-3-1.*, export"), a check equal to its
  expected text, "..." and wildcard file names ("name.*"). Placeholders in `command`:
  `{run}` (`PYTHONPATH=$AASINTEROP/scripts python -m aasinterop.run`), `{compare}` (`{run} --compare-only`),
  `{pack}` (`$AASINTEROP/pack`), `{aascore_json}` / `{aascore_xml}` (aas-core3.1 read + verify one-liners that print
  `<n> errors` and exit 1 on any error), `{rerun_pack[:tool]}` (the whole pack through the tool, default the client
  tool, into `retest/pack-<tool>`), `{cells[:tool]:feature,...}` (print those cells of that re-run's matrix).
  An unknown placeholder fails the emit.
- Conventions for the commands: `AASINTEROP` points at this skill folder; commands run from the folder holding the
  client's files and adapter; `exports/<name>/export.aasx` is the tool's export of `pack/<name>` or of the client file
  `<name>` (the layout of `<out-dir>/runs/<tool>/<name>/`); `AAS.xsd` / `aas.json` are the official schemas of the
  revision (github.com/admin-shell-io/aas-specs-metamodel). Client regression tests are named with the client's own
  runner in the client's annotations, never in this repository.

## Double-check before keeping a lossy / rejected result (a false positive is worse than a miss)
- Is it a default, a lexical form, an order or an empty structure? (the comparator already excludes those; check the
  `normalised` entries when in doubt).
- Is the input itself valid? (aas-audit on the client file). If not, the client's file is the cause.
- Is the revision supported by the tool? (n/a, never "rejected").
- Isolate package-level causes on a COPY of the client file in the client folder (one change at a time) before
  naming the fix; record the experiment in the finding.
- For the client tool: confirm the drop point in its source (dump the editor state; read the mapper) before writing a
  file/line location; say "not traced" when it was not.

## Tests
`../aas-audit/.venv/bin/python tests/run_tests.py`: the committed pack is byte-identical to a regeneration; aas-audit
finds no invalid/unverified item in the pack; comparator cases (reordering, lexical forms, defaults, empty
structures, Entity statement loss, SML order); two engine runs give byte-identical matrix.json and results.json; a
planted tool that drops qualifiers is lossy on qualifiers only and a planted tool that rejects Entity is rejected on
Entity only; the reference SDK preserves every feature; the unrunnable tool is unverified; emitted findings pass
service-report validation; every finding has structured acceptance_criteria and no recommendation carries inline
criteria; criterion parsing (structured; plain strings, fragments, check = expected and "..." refused); the
client-tool paths (planted tools relabelled as the client's tool, nothing re-run) with structured and generic criteria, placeholders expanded, and the
re-run filter finding the planted loss (not vacuous). Bar: all pass (293 checks).

## Limits
- AASX Package Explorer is not automated (Windows GUI; manual procedure in references/tools.md). The BaSyx Java leg needs
  a running container; without one it is UNVERIFIED, never compatible.
- The oracle ignores an `xsi:schemaLocation` / `xsi:noNamespaceSchemaLocation` hint on the XML root (an XML Schema
  instance attribute, not AAS content; the same as `$schema` in JSON). Relationships marked `TargetMode="External"`
  are not followed (OPC: outside the package); the unreadable-package reason names them.
- Annotation `tool_limitations` (one entry per tool: title, cause, impact, fix, acceptance) turns every per-feature
  limitation of that tool into one consolidated finding, for a tool-wide cause.
- aas-test-engines checks 3.0 only; on 3.1 JSON it is advisory.
- A client-tool adapter that mirrors code it cannot import (a UI closure) must say so in its notes and in the
  report's limitations.
- Revisions 3.0 and 3.1 only (no 3.2 SDK).
