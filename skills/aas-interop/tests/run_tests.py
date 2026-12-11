"""aas-interop self-test. Run with aas-audit's venv (aas-core3.0/3.1, aas-test-engines, lxml, jsonschema):

    ../aas-audit/.venv/bin/python tests/run_tests.py

1. The committed test pack is exactly what pack.py generates (byte for byte, manifest included).
2. The pack is valid: aas-audit reports no INVALID and no UNVERIFIED file check on any of its documents.
3. The comparator: reordering, lexical forms, metamodel defaults and empty structures are not losses; a deletion is
   a loss attributed to the right feature; a whole element lost inside an Entity is attributed to the Entity.
4. Matrix generation is deterministic: two runs give byte-identical matrix.json and results.json.
5. A planted lossy tool (drops qualifiers) is detected on the qualifiers feature and nowhere else; a planted
   rejecting tool (rejects Entity) is detected on the Entity feature and nowhere else; the reference SDK preserves
   every feature.
6. Findings from a run validate against the service-report schema and quality rules, and every finding carries
   structured acceptance_criteria ({check, method, expected, command?}); no recommendation carries inline criteria.
7. Acceptance criteria on the client-tool paths (planted tools relabelled as the client's tool, nothing re-run):
   structured annotation criteria with placeholders, legacy plain-string criteria, generic groups and the auditor
   re-run criterion, whose own filter command finds the planted loss (it is not vacuous).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SKILLS = os.path.dirname(SKILL)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
from aasinterop import canon, emit, pack, run  # noqa: E402

OUT = os.path.join(HERE, "out")
FAILS: list = []
PASSES = [0]


def check(cond: bool, msg: str) -> None:
    if cond:
        PASSES[0] += 1
    else:
        FAILS.append(msg)
        print("FAIL:", msg)


def sha(p: str) -> str:
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def t_pack_reproducible():
    with tempfile.TemporaryDirectory() as d:
        pack.build(d)
        names = sorted(n for n in os.listdir(d))
        committed = sorted(n for n in os.listdir(pack.DEFAULT_OUT) if not n.startswith("."))
        check(names == committed, "pack file list differs from the committed pack: %s" % sorted(set(names) ^ set(committed)))
        for n in names:
            if n in committed:
                check(sha(os.path.join(d, n)) == sha(os.path.join(pack.DEFAULT_OUT, n)), "pack file %s is not reproducible" % n)
    m = json.load(open(os.path.join(pack.DEFAULT_OUT, "manifest.json")))
    check(len(m["files"]) == len([f for f in pack.ORDER if f not in pack.PACKAGE_FEATURES]) * 6 + len(pack.PACKAGE_FEATURES) * 2, "manifest size")
    check({e["feature"] for e in m["files"]} == set(pack.ORDER), "every feature has documents")


def t_pack_valid():
    out = os.path.join(OUT, "pack-audit.json")
    os.makedirs(OUT, exist_ok=True)
    r = subprocess.run([sys.executable, "-m", "aasaudit.audit", "--input", pack.DEFAULT_OUT, "--client", "aas-interop pack", "--out", out],
                       cwd=os.path.join(SKILLS, "aas-audit", "scripts"), capture_output=True, text=True)
    check(r.returncode == 0, "aas-audit failed on the pack: %s" % r.stderr[-400:])
    if r.returncode:
        return
    doc = json.load(open(out))
    bad = [f["title"] for f in doc["findings"] if f["verdict"] in ("invalid", "unverified")]
    check(not bad, "aas-audit reports invalid/unverified items on the pack: %s" % bad)
    file_area = [a for a in doc["scorecard"]["areas"] if a["area"] == "file"][0]
    check(file_area["checks_invalid"] == 0 and file_area["checks_unverified"] == 0 and file_area["checks_valid"] > 1000, "file checks on the pack: %s" % file_area)


def t_comparator():
    p = os.path.join(pack.DEFAULT_OUT, "collection-3-1.aas.json")
    a, rev, err = canon.read(open(p, "rb").read(), "json", "3.1")
    check(err is None and rev == "3.1", "read collection document")
    b = copy.deepcopy(a)
    b["submodels"][0]["submodelElements"].reverse()
    lvl1 = b["submodels"][0]["submodelElements"][-1]
    lvl1["value"].reverse()
    check(canon.diff(a, b) == [], "reordering SubmodelElementCollection children is not a loss")
    # language strings reordered, numeric lexical form, default kind, empty administration
    q, _, _ = canon.read(open(os.path.join(pack.DEFAULT_OUT, "lang-strings-3-1.aas.json"), "rb").read(), "json", "3.1")
    r_ = copy.deepcopy(q)
    r_["submodels"][0]["submodelElements"][0]["description"].reverse()
    r_["submodels"][0].pop("kind")
    r_["submodels"][0]["administration"] = {}
    ds = canon.diff(q, r_)
    check(all(d["kind"] == "normalised" for d in ds), "language order, default kind and empty administration are not losses: %s" % ds)
    prop, _, _ = canon.read(open(os.path.join(pack.DEFAULT_OUT, "property-3-1.aas.json"), "rb").read(), "json", "3.1")
    pp = copy.deepcopy(prop)
    for el in pp["submodels"][0]["submodelElements"]:
        if el["idShort"] == "Ratio":
            el["value"] = "1.25E-1"
        if el["idShort"] == "Text":
            el.pop("valueId")
    ds = canon.diff(prop, pp)
    kinds = sorted((d["feature"], d["kind"]) for d in ds)
    check(kinds == [("property", "missing"), ("property", "normalised")], "xs:double 0.125 vs 1.25E-1 normalised, valueId lost: %s" % kinds)
    ent, _, _ = canon.read(open(os.path.join(pack.DEFAULT_OUT, "entity-3-1.aas.json"), "rb").read(), "json", "3.1")
    ee = copy.deepcopy(ent)
    machine = [e for e in ee["submodels"][0]["submodelElements"] if e["idShort"] == "Machine"][0]
    machine["statements"] = [s for s in machine["statements"] if s["idShort"] != "Weight"]
    ds = canon.diff(ent, ee)
    check([(d["feature"], d["kind"]) for d in ds] == [("entity", "missing")], "a statement lost inside an Entity is an Entity loss: %s" % ds)
    lst, _, _ = canon.read(open(os.path.join(pack.DEFAULT_OUT, "list-3-1.aas.json"), "rb").read(), "json", "3.1")
    ll = copy.deepcopy(lst)
    meas = [e for e in ll["submodels"][0]["submodelElements"] if e["idShort"] == "Measurements"][0]
    meas["value"].reverse()
    ds = canon.diff(lst, ll)
    check(any(d["feature"] == "list" and d["kind"] == "changed" for d in ds), "SubmodelElementList order is significant: %s" % ds)


def check_acceptance(doc: dict, label: str) -> None:
    fs = doc["findings"]
    check(bool(fs) and all(f.get("acceptance_criteria") for f in fs), "%s: every finding has acceptance_criteria: %s" % (label, [f["id"] for f in fs if not f.get("acceptance_criteria")]))
    check(not [f["id"] for f in fs if "Acceptance criteria:" in f["recommendation"]], "%s: no recommendation carries inline acceptance criteria" % label)
    bad = [(f["id"], c) for f in fs for c in f.get("acceptance_criteria", [])
           if not (c.get("check") and c.get("expected") and c.get("method") in emit.METHODS) or (c["method"] == "command" and not c.get("command"))
           or set(c) - {"check", "method", "expected", "command"}]
    check(not bad, "%s: malformed acceptance criteria: %s" % (label, bad[:3]))
    left = [(f["id"], c["command"][:80]) for f in fs for c in f.get("acceptance_criteria", [])
            if re.search(r"\{(run|compare|pack|aascore_\w+|rerun_pack[^}]*|cells[^}]*)\}", c.get("command", ""))]
    check(not left, "%s: unexpanded placeholders in acceptance commands: %s" % (label, left[:3]))


def validate(fj: str) -> str:
    v = subprocess.run(["node", os.path.join(SKILLS, "service-report", "scripts", "validate.mjs"), fj], capture_output=True, text=True)
    check(v.returncode == 0, "service-report rejects %s: %s" % (os.path.basename(fj), (v.stdout + v.stderr)[-600:]))
    m = re.search(r"critical/high/medium covered: (\d+) of (\d+)", v.stdout)
    check(bool(m) and m.group(1) == m.group(2), "validate.mjs: every critical/high/medium finding has criteria: %s" % (m.group(0) if m else v.stdout[-300:]))
    return v.stdout


def t_criterion():
    for legacy in ("Open pack/x-3-1.aas.json, export: the qualifiers survive.", "A regression test covers a JSON-only package."):
        try:
            emit.criterion(legacy)
            check(False, "a plain-string criterion must be refused (it yields fragments): %r" % legacy)
        except ValueError:
            check(True, "")
    for vague in ({"check": "Open pack/x-3-1.*, export", "method": "manual", "expected": "no difference"},
                  {"check": "The row reads Preserved", "method": "manual", "expected": "The row reads Preserved"},
                  {"check": "c", "method": "manual", "expected": "a 'nonce-...' source"}):
        try:
            emit.criterion(vague)
            check(False, "a vague criterion must be refused: %s" % vague)
        except ValueError:
            check(True, "")
    c = emit.criterion({"check": "c", "method": "command", "command": "{run} --compare-only {pack}/a b", "expected": "e"}, lambda s: s.replace("{run}", "R").replace("{pack}", "P"))
    check(c["command"] == "R --compare-only P/a b", "structured criterion keeps its fields and expands placeholders: %s" % c)
    for badc in ({"check": "c", "expected": "e"}, {"check": "c", "method": "command", "expected": "e"}, {"check": "c", "method": "eyeball", "expected": "e"}):
        try:
            emit.criterion(badc)
            check(False, "criterion %s must be refused" % badc)
        except ValueError:
            check(True, "")


def t_acceptance_client_paths():
    a = os.path.join(OUT, "run-a")
    res = json.load(open(os.path.join(a, "results.json")))
    for t in res["tools"]:
        if t["key"].startswith("planted-"):
            t["role"] = "client"
    rj = os.path.join(OUT, "results-client.json")
    json.dump(res, open(rj, "w"))
    common = {"title": "Planted tool loses qualifiers", "summary": "s", "impact": "i", "fix": "Keep qualifiers.", "severity": "medium"}
    ann = {"client_tool_command": "node adapter.mjs --in <file> --out-dir <dir> (self-test)", "groups": [
        dict(common, key="q-structured", match={"tools": ["planted-drop-qualifiers"], "features": ["qualifiers"], "path_regex": "^Submodel InteropSubmodel\\.qualifiers"},
             acceptance=[{"check": "Matrix row Qualifiers", "method": "command", "command": "{rerun_pack} && {cells:qualifiers}", "expected": "Prints {'qualifiers': 'preserved'}."}]),
        dict(common, key="q-legacy", title="Planted tool loses element qualifiers", match={"tools": ["planted-drop-qualifiers"], "features": ["qualifiers"]},
             acceptance=[{"check": "pack/qualifiers-3-1.aas.json, opened in the client tool and exported (exports/qualifiers-3-1.aas.json/export.aasx), keeps every qualifier",
                          "method": "command", "command": "{compare} {pack}/qualifiers-3-1.aas.json exports/qualifiers-3-1.aas.json/export.aasx",
                          "expected": "The comparison lists no difference of feature qualifiers"},
                         {"check": "A regression test exports an opened element with two qualifiers and asserts both survive", "method": "test",
                          "command": "npx jest __tests__/qualifiers.test.ts", "expected": "Jest reports the test as passed; exit 0"}])]}
    aj = os.path.join(OUT, "ann-client.json")
    json.dump(ann, open(aj, "w"))
    fj = os.path.join(OUT, "findings-client.json")
    r = subprocess.run([sys.executable, "-m", "aasinterop.emit", "--results", rj, "--matrix", os.path.join(a, "matrix.json"), "--annotations", aj,
                        "--client", "Self-test", "--out", fj, "--date", "2026-01-01"], cwd=os.path.join(SKILL, "scripts"), capture_output=True, text=True)
    check(r.returncode == 0, "emit (client paths) failed: %s" % r.stderr[-400:])
    if r.returncode:
        return
    validate(fj)
    doc = json.load(open(fj))
    check_acceptance(doc, "client paths")
    by = {f["title"]: f for f in doc["findings"]}
    st = by.get("Planted tool loses qualifiers", {}).get("acceptance_criteria", [])
    check(len(st) == 2 and "--pack --tools planted-drop-qualifiers --client-tool planted-drop-qualifiers" in st[0].get("command", "") and "'node adapter.mjs'" in st[0]["command"]
          and 'r["cells"]["planted-drop-qualifiers"]' in st[0]["command"], "structured criterion: placeholders expand to the pack re-run and the matrix cell: %s" % st[:1])
    lg = by.get("Planted tool loses element qualifiers", {}).get("acceptance_criteria", [])
    check(len(lg) == 3 and lg[0]["method"] == "command" and lg[0]["command"].startswith("PYTHONPATH=$AASINTEROP/scripts python -m aasinterop.run --compare-only $AASINTEROP/pack/qualifiers-3-1.aas.json")
          and lg[1]["method"] == "test", "structured criteria keep their order, the compare placeholder expands: %s" % lg[:2])
    rr = (lg or [{}])[-1]
    check(rr.get("method") == "command" and "retest/q-legacy/results.json" in rr.get("command", "") and re.match(r'Prints "\d+ runs; 0 differences; 0 rejected"', rr.get("expected", "")),
          "the auditor re-run closes every client group: %s" % rr)
    if rr.get("command"):
        # the re-run's own filter, applied to the run that found the loss, must report it
        os.makedirs(os.path.join(OUT, "retest", "q-legacy"), exist_ok=True)
        import shutil
        shutil.copy(rj, os.path.join(OUT, "retest", "q-legacy", "results.json"))
        p = subprocess.run(["bash", "-c", rr["command"].split(" && ", 1)[1]], cwd=OUT, capture_output=True, text=True, env=dict(os.environ, PATH=os.path.dirname(sys.executable) + ":" + os.environ["PATH"]))
        m = re.match(r"(\d+) runs; (\d+) differences; (\d+) rejected", p.stdout.strip())
        check(bool(m) and int(m.group(2)) > 0, "the re-run filter finds the planted loss (not vacuous): %s %s" % (p.stdout, p.stderr[-200:]))
    gen = [f for f in doc["findings"] if f["title"].startswith("planted") or "conformant reader" in f["title"]]
    check(any({c["method"] for c in f["acceptance_criteria"]} >= {"command", "validator", "schema"} for f in gen), "the generic invalid-output group has re-run, aas-core and XSD criteria: %s" % [f["title"] for f in gen])
    # without annotations: the generic difference group gets the matrix row, the regression test and the re-run
    fj2 = os.path.join(OUT, "findings-client-generic.json")
    r = subprocess.run([sys.executable, "-m", "aasinterop.emit", "--results", rj, "--matrix", os.path.join(a, "matrix.json"),
                        "--client", "Self-test", "--out", fj2, "--date", "2026-01-01"], cwd=os.path.join(SKILL, "scripts"), capture_output=True, text=True)
    check(r.returncode == 0, "emit (generic client groups) failed: %s" % r.stderr[-400:])
    if r.returncode:
        return
    validate(fj2)
    doc2 = json.load(open(fj2))
    check_acceptance(doc2, "generic client groups")
    gq = [f for f in doc2["findings"] if "loses qualifiers" in f["title"].lower()]
    ac = gq[0]["acceptance_criteria"] if gq else []
    check(len(ac) == 3 and "{'qualifiers': 'preserved'}" in ac[0]["expected"] and ac[1]["method"] == "test" and "pack/qualifiers-3-1.aas.json" not in ac[1]["expected"]
          and "qualifiers-3-1.aas.json" in ac[1]["expected"] and "retest/gen-planted-drop-qualifiers-qualifiers-lost/results.json" in ac[2].get("command", ""),
          "generic lost-feature group: matrix row, named pack files, re-run: %s" % ac)


def run_engine(out_dir: str, tools: str) -> dict:
    r = subprocess.run([sys.executable, "-m", "aasinterop.run", "--pack", "--planted", "--tools", tools, "--out-dir", out_dir],
                       cwd=os.path.join(SKILL, "scripts"), capture_output=True, text=True)
    check(r.returncode == 0, "engine run failed: %s" % r.stderr[-600:])
    return json.load(open(os.path.join(out_dir, "matrix.json")))


def t_matrix_and_planted():
    tools = "aas-core-3-1,planted-drop-qualifiers,planted-reject-entity,aasx-package-explorer"
    a, b = os.path.join(OUT, "run-a"), os.path.join(OUT, "run-b")
    m = run_engine(a, tools)
    run_engine(b, tools)
    for f in ("matrix.json", "results.json"):
        check(sha(os.path.join(a, f)) == sha(os.path.join(b, f)), "%s is not deterministic" % f)
    cells = {(r["feature"], k): c["status"] for r in m["features"] for k, c in r["cells"].items()}
    for f in pack.ORDER:
        st = cells[(f, "aas-core-3-1")]
        check(st in ("preserved", "n/a"), "aas-core 3.1 preserves %s (got %s)" % (f, st))
        exp_l = "lossy" if f == "qualifiers" else ("preserved", "n/a")
        st = cells[(f, "planted-drop-qualifiers")]
        check(st == exp_l if isinstance(exp_l, str) else st in exp_l, "planted lossy tool: %s is %s" % (f, st))
        st = cells[(f, "planted-reject-entity")]
        check(st == "rejected" if f == "entity" else st in ("accepted", "n/a"), "planted rejecting tool: %s is %s" % (f, st))
        check(cells[(f, "aasx-package-explorer")] == "unverified", "a tool that cannot run is unverified, never compatible (%s)" % f)
    q = [r for r in m["features"] if r["feature"] == "qualifiers"][0]["cells"]["planted-drop-qualifiers"]
    lost = [d for v in q["variants"].values() for d in v["differences"]]
    check(lost and all(d["feature"] == "qualifiers" and d["kind"] == "missing" for d in lost), "planted loss is reported as lost qualifiers: %s" % lost[:3])
    # findings from the run validate with service-report
    fj = os.path.join(a, "findings.json")
    r = subprocess.run([sys.executable, "-m", "aasinterop.emit", "--results", os.path.join(a, "results.json"), "--matrix", os.path.join(a, "matrix.json"),
                        "--client", "Self-test", "--out", fj, "--date", "2026-01-01"], cwd=os.path.join(SKILL, "scripts"), capture_output=True, text=True)
    check(r.returncode == 0, "emit failed: %s" % r.stderr[-400:])
    validate(fj)
    doc = json.load(open(fj))
    check_acceptance(doc, "pack run")
    check(any(f["verdict"] == "unverified" and "AASX Package Explorer" in f["title"] for f in doc["findings"]), "the tool that cannot run becomes an unverified finding")


def t_readers_and_java():
    """Oracle tolerance and strictness, the BaSyx Java leg's availability gate, and consolidated tool limitations."""
    import io as _io
    import zipfile as _zf
    from aasinterop import adapters, opc
    base = open(os.path.join(pack.DEFAULT_OUT, "baseline-3-1.aas.xml"), "rb").read()
    ref, _, err0 = canon.read(base, "xml", "3.1")
    check(err0 is None, "baseline XML reads")
    tag = re.search(rb"<(?:\w+:)?environment\b[^>]*>", base).group(0)
    hinted = base.replace(tag, tag[:-1] + b' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="https://admin-shell.io/aas/3/1 AAS.xsd">', 1)
    got, _, err = canon.read(hinted, "xml", "3.1")
    check(err is None and canon.diff(ref, got) == [], "an xsi:schemaLocation hint on the root is not content and does not block the oracle (%s)" % err)
    other = base.replace(tag, tag[:-1] + b' xmlns:foo="urn:example:foo" foo:schemaLocation="x">', 1)
    _, _, err2 = canon.read(other, "xml", "3.1")
    check(err2 is not None, "control: an attribute named schemaLocation in another namespace is not stripped (oracle still rejects it)")
    pkg = open(os.path.join(pack.DEFAULT_OUT, "baseline-3-1.aasx"), "rb").read()
    check(opc.Package(pkg).error is None, "control: the pack package is readable")
    buf = _io.BytesIO()
    zin, zout = _zf.ZipFile(_io.BytesIO(pkg)), _zf.ZipFile(buf, "w")
    for i in zin.infolist():
        d = zin.read(i)
        if i.filename.endswith(".rels"):
            d = d.replace(b"<Relationship ", b'<Relationship TargetMode="External" ')
        zout.writestr(i, d)
    zout.close()
    e = opc.Package(buf.getvalue()).error or ""
    check("no aas-spec part reachable" in e and 'TargetMode="External"' in e, "relationships marked TargetMode=External make the package unreadable and the reason says so: %s" % e[:160])
    old = os.environ.get("AAS_INTEROP_BASYX_URL")
    os.environ["AAS_INTEROP_BASYX_URL"] = "http://127.0.0.1:9"
    try:
        ok, why = adapters.BasyxServer().available()
    finally:
        if old is None:
            os.environ.pop("AAS_INTEROP_BASYX_URL", None)
        else:
            os.environ["AAS_INTEROP_BASYX_URL"] = old
    check(not ok and "references/tools.md" in why, "BaSyx Java leg: no server -> not available (never compatible), with the start procedure named: %s" % why[:120])
    # consolidated per-tool limitation (annotation tool_limitations) versus per-feature findings
    a = os.path.join(OUT, "run-a")
    res = json.load(open(os.path.join(a, "results.json")))
    res["input_files"] = {"client.aasx": {"features": ["baseline", "qualifiers"], "revision": "3.1", "format": "aasx", "sha256": "0" * 64, "readable_by_oracle": True, "oracle_errors": []}}
    rp = os.path.join(OUT, "results-lim.json")
    json.dump(res, open(rp, "w"))
    outs = {}
    for label, ann in (("per-feature", {}), ("consolidated", {"tool_limitations": [{"tool": "planted-drop-qualifiers", "title": "Planted tool: one consolidated limitation", "cause": "planted", "impact": "planted", "fix": "planted",
                                                                                     "acceptance": [{"check": "Partner guidance is published", "method": "review", "expected": "A published note names the tool."}]}]})):
        ap = os.path.join(OUT, "ann-%s.json" % label)
        json.dump(ann, open(ap, "w"))
        fj = os.path.join(OUT, "lim-%s.json" % label)
        r = subprocess.run([sys.executable, "-m", "aasinterop.emit", "--results", rp, "--matrix", os.path.join(a, "matrix.json"), "--annotations", ap,
                            "--client", "Self-test", "--out", fj, "--date", "2026-01-01"], cwd=os.path.join(SKILL, "scripts"), capture_output=True, text=True)
        check(r.returncode == 0, "emit (%s) failed: %s" % (label, r.stderr[-300:]))
        outs[label] = [f["title"] for f in json.load(open(fj))["findings"] if "Planted" in f["title"] or "planted" in f["title"].lower()]
    check(any("Qualifiers" in t or "qualifier" in t.lower() for t in outs["per-feature"]), "control: without the annotation the lossy feature is a per-feature limitation finding: %s" % outs["per-feature"])
    check(outs["consolidated"] == ["Planted tool: one consolidated limitation"], "with tool_limitations the tool's limitations become one finding: %s" % outs["consolidated"])


def main() -> int:
    for t in (t_pack_reproducible, t_pack_valid, t_comparator, t_criterion, t_matrix_and_planted, t_acceptance_client_paths, t_readers_and_java):
        print("--", t.__name__)
        t()
    print("%d passed, %d failed" % (PASSES[0], len(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
