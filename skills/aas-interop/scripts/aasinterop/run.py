"""aas-interop engine: every input file x every tool -> load, write back, compare with the independent oracle.

    python -m aasinterop.run --pack [--client-tool KEY NAME VERSION "CMD"] [--input <client file or folder>]... \
        --out-dir <dir> [--tools aas-core-3-0,basyx-python-2,...] [--client "<name>"] [--date YYYY-MM-DD]
    python -m aasinterop.run --compare-only <input> <output>       (manual tools: classify a saved file)

Writes <out-dir>/results.json (every run with its status and differences), matrix.json (feature x tool, from the
pack runs) and findings.json (service-report schema, via emit.py). Deterministic for the same inputs and tools:
runs are processed in sorted order and no timestamps or temporary paths are written into the results.

Statuses (worst first):
    rejected        the tool failed to load the document, or silently read nothing
    invalid-output  the tool wrote a document the oracle cannot read or that violates the metamodel
    lossy           content lost, altered or invented between input and output (each difference listed)
    normalised      only lexical differences with equal values (for example 1.0 vs 1 for xs:double)
    preserved       round trip without any difference
    accepted        check-only tool: no error reported
    n/a             the tool does not handle this revision/format by design (baseline document rejected or declared)
    unverified      the tool could not be run here (reason recorded)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

from . import adapters, canon, opc, pack

STATUS_ORDER = ["rejected", "invalid-output", "lossy", "normalised", "preserved", "accepted", "n/a", "unverified"]
SEVERITY_OF = {s: i for i, s in enumerate(STATUS_ORDER)}


def worst(statuses: List[str]) -> str:
    real = [s for s in statuses if s not in ("n/a", "unverified")]
    if real:
        return min(real, key=lambda s: SEVERITY_OF[s])
    if "n/a" in statuses:
        return "n/a"
    return "unverified"


# ------------------------------------------------------------------ reading a document (input or output) through the oracle
class Doc:
    """One AAS document: a plain JSON/XML file or a package with its spec parts, read through aas-core."""

    def __init__(self, path: str, fmt: str, rev_hint: Optional[str]):
        self.path, self.fmt = path, fmt
        self.data = open(path, "rb").read()
        self.parts: List[dict] = []  # {name, kind, jsonable, revision, error, verify_errors}
        self.package: Optional[opc.Package] = None
        self.error: Optional[str] = None
        if fmt == "aasx":
            self.package = opc.Package(self.data)
            if self.package.error and not self.package.spec_parts:
                self.error = self.package.error
                return
            for name in self.package.spec_parts:
                raw = self.package.read(name)
                if raw is None:
                    self.parts.append({"name": name, "kind": opc.kind_of(name), "jsonable": None, "revision": None, "error": "spec part %s missing from the ZIP" % name})
                    continue
                self.parts.append(read_part(name, opc.kind_of(name), raw, rev_hint))
        else:
            self.parts.append(read_part(os.path.basename(path), fmt, self.data, rev_hint))

    def readable(self) -> List[dict]:
        return [p for p in self.parts if p["jsonable"] is not None]


def read_part(name: str, kind: str, raw: bytes, rev_hint: Optional[str]) -> dict:
    j, rev, err = canon.read(raw, kind, rev_hint)
    vio: List[str] = []
    if j is not None:
        vio = verify(j, rev)
    return {"name": name, "kind": kind, "jsonable": j, "revision": rev, "error": err, "verify_errors": vio}


def verify(j: dict, rev: str) -> List[str]:
    J, X = canon.sdk(rev)
    V = __import__("aas_core3.verification" if rev == "3.0" else "aas_core3_1.verification", fromlist=["verify"])
    try:
        env = J.environment_from_jsonable(j)
        return ["%s: %s" % (e.path, e.cause) for e in list(V.verify(env))[:20]]
    except Exception as e:  # noqa: BLE001
        return ["%s" % e]


def is_empty(j: dict) -> bool:
    return not (j.get("assetAdministrationShells") or j.get("submodels") or j.get("conceptDescriptions"))


# ------------------------------------------------------------------ one run
def compare(inp: Doc, out: Doc) -> Tuple[str, List[dict], List[str]]:
    """(status, differences, notes) of an output document against its input."""
    notes: List[str] = []
    if out.error:
        return "invalid-output", [], ["output package unreadable: %s" % out.error]
    readable = out.readable()
    if not readable:
        errs = [p["error"] for p in out.parts if p["error"]]
        return "invalid-output", [], ["the oracle cannot read any spec part of the output: %s" % "; ".join(errs[:3])]
    status = "preserved"
    diffs: List[dict] = []
    in_parts = inp.readable()
    for op in out.parts:
        if op["jsonable"] is None:
            status = "invalid-output"
            notes.append("output part %s unreadable by the oracle: %s" % (op["name"], op["error"]))
            continue
        ip = next((p for p in in_parts if p["kind"] == op["kind"]), in_parts[0])
        if op["verify_errors"] and not ip["verify_errors"]:
            status = "invalid-output"
            notes.append("output part %s violates the metamodel (aas-core %s): %s" % (op["name"], op["revision"], "; ".join(op["verify_errors"][:3])))
        if ip["revision"] != op["revision"]:
            notes.append("revision changed: input %s, output part %s written as %s" % (ip["revision"], op["name"], op["revision"]))
        if is_empty(op["jsonable"]) and not is_empty(ip["jsonable"]):
            return "rejected", [], notes + ["the tool reported success but the output part %s is empty: nothing was read" % op["name"]]
        for d in canon.diff(ip["jsonable"], op["jsonable"]):
            d = dict(d, part=op["name"] if out.fmt == "aasx" else None)
            diffs.append(d)
    if inp.package is not None:
        diffs += package_diffs(inp, out)
    if any(d["kind"] != "normalised" for d in diffs):
        status = worst([status, "lossy"])
    elif diffs:
        status = worst([status, "normalised"])
    return status, diffs, notes


def package_diffs(inp: Doc, out: Doc) -> List[dict]:
    """Supplementary files and the thumbnail must survive with the same bytes (paths may change)."""
    res: List[dict] = []
    if out.package is None:
        return res
    in_j = inp.readable()[0]["jsonable"] if inp.readable() else {}
    out_r = out.readable()
    out_j = out_r[0]["jsonable"] if out_r else {}
    out_files = dict(canon.file_elements(out_j))
    for path, value in canon.file_elements(in_j):
        raw = inp.package.read(value) if not value.startswith(("http://", "https://", "urn:")) else None
        if raw is None:
            continue  # external reference or not in the input package
        ov = out_files.get(path)
        got = out.package.read(ov) if isinstance(ov, str) else None
        if got is None:
            res.append({"feature": "file", "kind": "missing", "path": "%s: supplementary part %s" % (path, value), "before": "%d bytes" % len(raw),
                        "after": "File value %s, no such part in the output package" % ov if ov else None, "part": None})
        elif got != raw:
            res.append({"feature": "file", "kind": "changed", "path": "%s: supplementary part %s" % (path, value), "before": "sha256 %s" % hashlib.sha256(raw).hexdigest()[:16],
                        "after": "sha256 %s" % hashlib.sha256(got).hexdigest()[:16], "part": None})
    if inp.package.thumbnail and inp.package.read(inp.package.thumbnail) is not None:
        t_in = inp.package.read(inp.package.thumbnail)
        t_out = out.package.read(out.package.thumbnail) if out.package.thumbnail else None
        if t_out is None:
            res.append({"feature": "shell-identity", "kind": "missing", "path": "package thumbnail %s" % inp.package.thumbnail, "before": "%d bytes" % len(t_in), "after": None, "part": None})
        elif t_out != t_in:
            res.append({"feature": "shell-identity", "kind": "changed", "path": "package thumbnail", "before": "sha256 %s" % hashlib.sha256(t_in).hexdigest()[:16],
                        "after": "sha256 %s" % hashlib.sha256(t_out).hexdigest()[:16], "part": None})
    return res


def renamed_file_values(diffs: List[dict], inp: Doc, out: Doc) -> List[dict]:
    """A File value changed only because the tool renamed the part, while the bytes survived: normalised."""
    if inp.package is None or out.package is None:
        return diffs
    keep = []
    for d in diffs:
        if d["feature"] == "file" and d["kind"] == "changed" and d["path"].endswith(".value") and d["before"] and d["after"]:
            a, b = inp.package.read(d["before"]), out.package.read(d["after"])
            if a is not None and a == b:
                d = dict(d, kind="normalised")
        keep.append(d)
    return keep


def run_one(tool: adapters.Tool, path: str, fmt: str, rev: Optional[str], spec_parts: List[str], workroot: str, label: str) -> dict:
    rec = {"tool": tool.key, "file": label, "format": fmt, "revision": rev}
    ok, why = tool.available()
    if not ok:
        return dict(rec, status="unverified", reason=why)
    na = tool.not_applicable(rev or "3.1", fmt)
    if na:
        return dict(rec, status="n/a", reason=na)
    work = os.path.join(workroot, tool.key, label)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    r = tool.run(path, fmt, rev or "3.1", spec_parts, work)
    rec.update({"messages": r.messages[:20], "notes": r.notes[:10]})
    if r.tool_verdict is not None:
        rec["tool_verdict"] = "valid" if r.tool_verdict else "invalid"
        rec["tool_verdict_messages"] = r.tool_verdict_messages[:20]
    if r.export_blocked:
        rec["export_blocked"] = True
    if not r.ok:
        return dict(rec, status="rejected", reason=r.error or "load failed")
    if tool.kind == "check":
        return dict(rec, status="accepted")
    if not r.outputs:
        return dict(rec, status="rejected", reason=r.error or "no output written")
    inp = Doc(path, fmt, rev)
    status_all, diffs_all, notes_all = [], [], []
    for out_path, out_fmt in r.outputs:
        out = Doc(out_path, out_fmt, rev)
        st, diffs, notes = compare(inp, out)
        diffs = renamed_file_values(diffs, inp, out)
        if st == "lossy" and all(d["kind"] == "normalised" for d in diffs):
            st = "normalised"
        status_all.append(st)
        diffs_all += diffs
        notes_all += notes
        rec.setdefault("output_parts", []).extend(["%s (%s)" % (p["name"], p["revision"] or "unreadable") for p in out.parts])
    rec["status"] = worst(status_all)
    if rec["status"] in ("rejected", "invalid-output"):
        rec["reason"] = "; ".join(notes_all[-2:]) or rec.get("reason")
    rec["differences"] = diffs_all
    rec["compare_notes"] = notes_all
    return rec


# ------------------------------------------------------------------ the pack and the matrix
def pack_entries() -> List[dict]:
    m = json.load(open(os.path.join(pack.DEFAULT_OUT, "manifest.json")))
    return m["files"]


def run_pack(tools: List[adapters.Tool], workroot: str) -> List[dict]:
    runs = []
    entries = sorted(pack_entries(), key=lambda e: (pack.ORDER.index(e["feature"]), e["revision"], e["format"]))
    for tool in tools:
        baseline: Dict[Tuple[str, str], dict] = {}
        for e in entries:
            path = os.path.join(pack.DEFAULT_OUT, e["file"])
            r = run_one(tool, path, e["format"], e["revision"], e.get("spec_parts", [e["format"]]), workroot, e["file"])
            r["feature"] = e["feature"]
            if e["feature"] == "baseline":
                baseline[(e["revision"], e["format"])] = r
            else:
                b = baseline.get((e["revision"], e["format"]))
                if b is not None and b["status"] == "rejected" and r["status"] in ("rejected", "invalid-output"):
                    r = dict(r, status="n/a", reason="the tool does not read AAS %s %s at all (baseline document rejected: %s)" % (e["revision"], e["format"], b.get("reason", "")[:200]))
            runs.append(r)
        for (rev, fmt), b in baseline.items():
            if b["status"] == "rejected":
                b["status"] = "n/a"
                b["reason"] = "the tool does not read AAS %s %s: %s" % (rev, fmt, b.get("reason", "")[:200])
    return runs


def whole_doc(feature: str) -> bool:
    """Documents that exist to test the document or the package as a whole: every difference in them counts."""
    return feature == "baseline" or feature in pack.PACKAGE_FEATURES


def build_matrix(runs: List[dict], tools: List[dict]) -> dict:
    """feature x tool. A cell aggregates the runs of that feature's documents (all revisions and formats) plus
    differences attributed to the feature in any other document of the pack."""
    cells: Dict[Tuple[str, str], dict] = {}
    for t in tools:
        for f in pack.ORDER:
            cells[(f, t["key"])] = {"variants": {}, "secondary": []}
    for r in runs:
        c = cells[(r["feature"], r["tool"])]
        v = "%s/%s" % (r["revision"], r["format"])
        own = [d for d in r.get("differences", []) if d["feature"] == r["feature"] or whole_doc(r["feature"])]
        st = r["status"]
        if st in ("lossy", "normalised") and r.get("differences"):
            # the run's status for THIS feature: only the differences attributed to it
            if not own:
                st = "preserved"
            elif all(d["kind"] == "normalised" for d in own):
                st = "normalised"
        c["variants"][v] = {"status": st, "reason": r.get("reason"), "differences": [d for d in own if d["kind"] != "normalised"][:12],
                            "normalised": len([d for d in own if d["kind"] == "normalised"]), "notes": r.get("compare_notes", [])[:4],
                            "tool_verdict": r.get("tool_verdict")}
        for d in r.get("differences", []):
            if d["feature"] != r["feature"] and not whole_doc(r["feature"]) and d["kind"] != "normalised":
                cells.setdefault((d["feature"], r["tool"]), {"variants": {}, "secondary": []})["secondary"].append(dict(d, file=r["file"]))
    rows = []
    for f in pack.ORDER:
        row = {"feature": f, "title": pack.FEATURES[f][0], "exercises": pack.FEATURES[f][1], "cells": {}}
        for t in tools:
            c = cells[(f, t["key"])]
            sts = [v["status"] for v in c["variants"].values()]
            if c["secondary"]:
                sts.append("lossy")
            status = worst(sts) if sts else "unverified"
            by = {}
            for v, x in sorted(c["variants"].items()):
                by.setdefault(x["status"], []).append(v)
            sec = sorted({(d["file"], d["kind"], d["path"]) for d in c["secondary"]})
            row["cells"][t["key"]] = {"status": status, "by_status": by, "variants": dict(sorted(c["variants"].items())),
                                   "secondary": [{"file": a, "kind": b, "path": p} for a, b, p in sec[:20]],
                                   "false_alarm": sorted(v for v, x in c["variants"].items() if x.get("tool_verdict") == "invalid")}
        rows.append(row)
    return {"schema": "aas-interop matrix 1.0", "pack_version": json.load(open(os.path.join(pack.DEFAULT_OUT, "manifest.json")))["version"],
            "revisions": list(pack.REVISIONS), "statuses": STATUS_ORDER, "tools": tools,
            "features": rows}


# ------------------------------------------------------------------ which pack features a document uses
def detect_features(doc: "Doc") -> List[str]:
    found = {"baseline"}
    for p in doc.readable():
        j = p["jsonable"]
        if len(j.get("assetAdministrationShells") or []) > 1:
            found.add("multiple-shells")
        if j.get("conceptDescriptions"):
            found.add("concept-descriptions")
        for sh in j.get("assetAdministrationShells") or []:
            ai = sh.get("assetInformation") or {}
            if sh.get("administration") or sh.get("derivedFrom") or ai.get("specificAssetIds") or ai.get("assetType") or ai.get("defaultThumbnail"):
                found.add("shell-identity")
        for sm in j.get("submodels") or []:
            if sm.get("supplementalSemanticIds") or sm.get("administration") or sm.get("kind") == "Template" or sm.get("category"):
                found.add("submodel-metadata")

        def walk(n, in_cd=False):
            if isinstance(n, dict):
                mt = n.get("modelType")
                if mt in canon.ELEMENT_FEATURE:
                    found.add(canon.ELEMENT_FEATURE[mt])
                if n.get("qualifiers"):
                    found.add("qualifiers")
                if n.get("extensions"):
                    found.add("extensions")
                if n.get("embeddedDataSpecifications"):
                    found.add("eds-iec61360")
                for k in ("description", "displayName"):
                    v = n.get(k)
                    if isinstance(v, list) and (len(v) > 1 or k == "displayName"):
                        found.add("lang-strings")
                if mt == "Property" and n.get("valueId"):
                    found.add("property")
                for v in n.values():
                    walk(v)
            elif isinstance(n, list):
                for v in n:
                    walk(v)
        walk(j)
    if doc.package is not None:
        kinds = [opc.kind_of(n) for n in doc.package.spec_parts]
        if kinds == ["json"]:
            found.add("package-json-spec")
        if "xml" in kinds and "json" in kinds:
            found.add("package-dual-spec")
        raw = doc.package.read("_rels/.rels") or b""
        if b"www.admin-shell.io/aasx/relationships" in raw:
            found.add("package-www-relationships")
    return [f for f in pack.ORDER if f in found]


# ------------------------------------------------------------------ client files
def detect_input(path: str) -> Tuple[str, Optional[str], List[str]]:
    low = path.lower()
    if low.endswith(".aasx"):
        p = opc.Package(open(path, "rb").read())
        kinds = [opc.kind_of(n) for n in p.spec_parts] or ["xml"]
        rev = None
        for n in p.spec_parts:
            if opc.kind_of(n) == "xml":
                rev = canon.xml_revision(p.read(n) or b"")
        return "aasx", rev, kinds
    if low.endswith(".json"):
        return "json", None, ["json"]
    data = open(path, "rb").read()
    return "xml", canon.xml_revision(data), ["xml"]


def discover(paths: List[str]) -> List[str]:
    out = []
    for p in paths:
        if os.path.isdir(p):
            for n in sorted(os.listdir(p)):
                if n.lower().endswith((".aasx", ".aas.json", ".aas.xml", ".json", ".xml")) and not n.startswith("."):
                    out.append(os.path.join(p, n))
        else:
            out.append(p)
    return out


def run_inputs(paths: List[str], tools: List[adapters.Tool], workroot: str) -> Tuple[List[dict], Dict[str, dict]]:
    runs, infos = [], {}
    for path in discover(paths):
        fmt, rev, spec = detect_input(path)
        d = Doc(path, fmt, rev)
        info = {"features": detect_features(d), "readable_by_oracle": bool(d.readable()),
                "oracle_errors": [p["error"] for p in d.parts if p["error"]] + [e for p in d.parts for e in p.get("verify_errors", [])][:10],
                "revision": rev or (d.readable()[0]["revision"] if d.readable() else None), "format": fmt}
        infos[os.path.basename(path)] = dict(info, sha256=sha256_file(path))
        for tool in tools:
            r = run_one(tool, path, fmt, rev, spec, workroot, os.path.basename(path))
            r["input"] = True
            runs.append(r)
    return runs, infos


def sha256_file(p: str) -> str:
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", action="store_true", help="run the interop test pack")
    ap.add_argument("--input", action="append", default=[], help="client file or folder (repeatable)")
    ap.add_argument("--client-tool", nargs=4, metavar=("KEY", "NAME", "VERSION", "CMD"), help="the client's own tool adapter")
    ap.add_argument("--client-tool-notes", default="")
    ap.add_argument("--tools", help="comma-separated tool keys to run (default: all)")
    ap.add_argument("--out-dir")
    ap.add_argument("--compare-only", nargs=2, metavar=("INPUT", "OUTPUT"))
    ap.add_argument("--planted", action="store_true", help="self-test: add the planted tools")
    ap.add_argument("--rebuild-matrix", action="store_true", help="rebuild matrix.json from <out-dir>/results.json without running any tool")
    a = ap.parse_args(argv)

    if a.rebuild_matrix:
        res = json.load(open(os.path.join(a.out_dir, "results.json")))
        json.dump(build_matrix(res["pack"], res["tools"]), open(os.path.join(a.out_dir, "matrix.json"), "w"), indent=1, ensure_ascii=False)
        print("matrix rebuilt")
        return 0

    if a.compare_only:
        i, o = a.compare_only
        fi, ri, _ = detect_input(i)
        fo, _, _ = detect_input(o)
        st, diffs, notes = compare(Doc(i, fi, ri), Doc(o, fo, ri))
        print(json.dumps({"status": st, "differences": diffs, "notes": notes}, indent=1, ensure_ascii=False))
        return 0

    tools = adapters.default_tools()
    if a.client_tool:
        k, n, v, c = a.client_tool
        tools.append(adapters.External(k, n, v, c, a.client_tool_notes))
    if a.planted:
        tools += [adapters.PlantedLossy(), adapters.PlantedRejecter()]
    if a.tools:
        keep = set(a.tools.split(","))
        tools = [t for t in tools if t.key in keep]
    os.makedirs(a.out_dir, exist_ok=True)
    workroot = os.path.join(a.out_dir, "runs")
    results = {"tools": [t.describe() | {"available": t.available()[0], "unavailable_reason": t.available()[1]} for t in tools], "pack": [], "inputs": []}
    if a.pack:
        results["pack"] = run_pack(tools, workroot)
        matrix = build_matrix(results["pack"], results["tools"])
        json.dump(matrix, open(os.path.join(a.out_dir, "matrix.json"), "w"), indent=1, ensure_ascii=False)
    if a.input:
        results["inputs"], results["input_files"] = run_inputs(a.input, tools, workroot)
    json.dump(results, open(os.path.join(a.out_dir, "results.json"), "w"), indent=1, ensure_ascii=False)
    tally: Dict[str, Dict[str, int]] = {}
    for r in results["pack"] + results["inputs"]:
        tally.setdefault(r["tool"], {}).setdefault(r["status"], 0)
        tally[r["tool"]][r["status"]] += 1
    for t, s in tally.items():
        print("%-28s %s" % (t, ", ".join("%s %d" % (k, v) for k, v in sorted(s.items(), key=lambda kv: SEVERITY_OF[kv[0]]))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
