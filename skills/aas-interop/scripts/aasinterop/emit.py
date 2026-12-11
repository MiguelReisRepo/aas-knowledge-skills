"""Findings (service-report schema 1.0) from an aas-interop run.

    python -m aasinterop.emit --results results.json [--matrix matrix.json] [--annotations root-causes.json] \
        --client "<name>" --out findings.json [--date YYYY-MM-DD] [--engagement-id ID] [--auditor NAME]

Four sources of findings:
  1. The client's own tool on the test pack (and on the client's files): every difference between input and output,
     grouped by feature and kind (lost / altered / invalid output / rejected / false alarm). INVALID by reproduction.
  2. Third-party tools on the client's files: rejected / lossy / invalid output. The finding says which side must
     change (the client's file, the third-party tool, or both) and why.
  3. Third-party limitations from the matrix on features the client's files use (the tool must change; the client
     gets the workaround). Advisory: VALID verdict, never presented as a defect in the client's files.
  4. Tools that could not be run here: UNVERIFIED, priced as the investigation, with the manual procedure.

Annotations (optional, written by the auditor in the client folder, never in this repository) add what the engine
cannot know: root cause, code location, precise fix, acceptance criteria, severity, effort. A rule matches
differences by tool, feature, kind and a path regex; matched differences leave the generic groups.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from typing import Dict, List, Optional, Tuple

from . import pack

SEV = ["critical", "high", "medium", "low", "info"]
EFFORT = {  # in sync with service-report/references/effort-model.md
    "round-trip-data-loss": (6, 16), "serializer-divergence": (4, 8), "package-structure-fix": (1, 4),
    "investigation": (1, 4), "file-structure-fix": (2, 6), "validator-rule-fix": (2, 6), "test-gap": (4, 12),
}
KIND_CLASS = {"missing": "lost", "changed": "altered", "added": "altered"}
STATUS_TEXT = {"preserved": "preserved", "normalised": "preserved (lexical only)", "accepted": "accepted (check only)", "lossy": "lossy",
               "invalid-output": "writes invalid output", "rejected": "rejected", "n/a": "not applicable", "unverified": "not verified"}


def listing(items: List[str], limit: int = 10) -> str:
    shown = items[:limit]
    more = len(items) - len(shown)
    return "; ".join(shown) + ("; and %d more" % more if more > 0 else "")


def plural(n: int, w: str, p: Optional[str] = None) -> str:
    return "%d %s" % (n, w if n == 1 else (p or w + "s"))


def effort(cls: str, assumptions: List[str], lo: Optional[float] = None, hi: Optional[float] = None) -> dict:
    a, b = EFFORT.get(cls, (1, 4))
    return {"class": cls, "hours_low": lo if lo is not None else a, "hours_high": hi if hi is not None else b, "assumptions": assumptions}


def variant(r: dict) -> str:
    return "%s %s" % (r.get("revision") or "?", {"json": "JSON", "xml": "XML", "aasx": "AASX"}.get(r["format"], r["format"]))


def _cut(v, n: int = 70) -> str:
    v = v or ""
    return v if len(v) <= n else v[: n - 3] + "..."


def diff_line(d: dict) -> str:
    d = dict(d, before=_cut(d.get("before")), after=_cut(d.get("after")))
    part = (" [%s part]" % d["part"].rsplit(".", 1)[-1].upper()) if d.get("part") else ""
    if d["kind"] == "missing":
        return "%s%s: lost (was %s)" % (d["path"], part, d["before"])
    if d["kind"] == "added":
        return "%s%s: added %s" % (d["path"], part, d["after"])
    return "%s%s: %s -> %s" % (d["path"], part, d["before"], d["after"])


def run_detail(r: dict, g: Optional[dict] = None, limit: int = 240) -> str:
    """What a run says about itself: the matching compare notes for a rule with reason_regex, else the reason, else the notes."""
    notes = r.get("compare_notes", []) or []
    rx = (g or {}).get("match", {}).get("reason_regex")
    if rx:
        hit = [n for n in notes + [r.get("reason") or ""] + (r.get("messages") or []) if n and re.search(rx, n)]
        if hit:
            return hit[0][:limit]
    return (r.get("reason") or "; ".join(notes) or "")[:limit]


# ------------------------------------------------------------------ acceptance criteria
# Every finding carries acceptance_criteria: [{check, method, expected, command?}] (service-report schema). Commands
# assume AASINTEROP points at this skill folder (pack/ and scripts/) and run from the folder that holds the client's
# files and adapter; "exports/<name>/export.aasx" is the tool's export of pack/<name> or of the client file <name>
# (the layout of <out-dir>/runs/<tool>/<name>/). Annotation criteria may use the placeholders of Builder.expand.
METHODS = ("test", "command", "validator", "schema", "manual", "review")
RUN = "PYTHONPATH=$AASINTEROP/scripts python -m aasinterop.run"
PACK = "$AASINTEROP/pack"
AASCORE_JSON = ("python -c 'import json,sys;from aas_core3_1 import jsonization as j,verification as v;"
                "e=j.environment_from_jsonable(json.load(open(sys.argv[1])));x=list(v.verify(e));print(len(x),\"errors\");sys.exit(1 if x else 0)'")
AASCORE_XML = ("python -c 'import sys;from aas_core3_1 import xmlization as x,verification as v;"
               "e=x.environment_from_file(sys.argv[1]);r=list(v.verify(e));print(len(r),\"errors\");sys.exit(1 if r else 0)'")
XSD_NOTE = "AAS.xsd of the AAS 3.1 release (github.com/admin-shell-io/aas-specs-metamodel, schemas/xml/AAS.xsd)"


def _pylit(v) -> str:
    """A Python literal safe inside a single-quoted shell string."""
    s = json.dumps(v)
    if "'" in s:
        raise ValueError("single quote in an acceptance command literal: %s" % s)
    return s


def criterion(a, expand=lambda s: s) -> dict:
    """One acceptance criterion from annotation data: an object {check, method, expected, command?}, command
    placeholders expanded. Plain strings are refused: split at ': ' they produced sentence fragments as checks
    ("Open pack/x-3-1.*, export") and checks equal to their expected text."""
    if not isinstance(a, dict):
        raise ValueError("acceptance criterion must be an object {check, method, expected, command?} naming the exact files, "
                         "the action, the command and the observable result; plain strings are no longer accepted: %r" % (a,))
    c = {k: a[k] for k in ("check", "method", "expected", "command") if a.get(k)}
    if c.get("method") not in METHODS or not c.get("check") or not c.get("expected"):
        raise ValueError("acceptance criterion needs check, expected and a method in %s: %s" % (METHODS, a))
    if c["method"] == "command" and not c.get("command"):
        raise ValueError("acceptance criterion with method 'command' needs the command: %s" % a)
    if c["check"].strip() == c["expected"].strip():
        raise ValueError("acceptance criterion: expected must state the observable result, not repeat the check: %s" % a)
    if re.search(r"\.\.\.|…", c["check"] + " " + c["expected"]) or re.search(r"[\w-]\.\*(?![\w(])", c["check"] + " " + c["expected"]):
        raise ValueError("acceptance criterion: name the exact files and values (no '...' and no 'name.*'): %s" % a)
    if c.get("command"):
        c["command"] = expand(c["command"])
    return c


def tool_label(t: dict) -> str:
    return t["name"] if t["version"] in t["name"] else "%s %s" % (t["name"], t["version"])


def norm_path(p: str) -> str:
    return re.sub(r"\[\d+\]", "[n]", p)


# ------------------------------------------------------------------ annotation matching
def rule_matches(rule: dict, tool: str, d: dict) -> bool:
    m = rule.get("match", {})
    if m.get("tools") and tool not in m["tools"]:
        return False
    if m.get("features") and d["feature"] not in m["features"]:
        return False
    if m.get("kinds") and d["kind"] not in m["kinds"]:
        return False
    if m.get("parts") and (d.get("part") or "").rsplit(".", 1)[-1] not in m["parts"]:
        return False
    if m.get("path_regex") and not re.search(m["path_regex"], d["path"]):
        return False
    return True


def run_matches(rule: dict, r: dict) -> bool:
    m = rule.get("match", {})
    if m.get("tools") and r["tool"] not in m["tools"]:
        return False
    if m.get("statuses") and r["status"] not in m["statuses"]:
        return False
    if m.get("reason_regex") and not re.search(m["reason_regex"], (r.get("reason") or "") + " " + " ".join(r.get("compare_notes", []) or []) + " " + " ".join(r.get("messages", []) or [])):
        return False
    if m.get("features") and r.get("feature") and r["feature"] not in m["features"]:
        return False
    if m.get("verdict") and r.get("tool_verdict") != m["verdict"]:
        return False
    return True


# ------------------------------------------------------------------ main builder
class Builder:
    def __init__(self, results: dict, matrix: Optional[dict], ann: dict, client: str):
        self.res, self.matrix, self.ann, self.client = results, matrix, ann, client
        self.tools = {t["key"]: t for t in results["tools"]}
        self.findings: List[dict] = []
        self.client_tools = [k for k, t in self.tools.items() if t["role"] == "client"]
        self.adapter_cmd = ann.get("client_tool_command", "<client adapter>")
        # the adapter invocation for `run --client-tool` (the descriptive command minus --in/--out-dir and comments)
        self.client_cmd = ann.get("client_tool_cmd") or self.adapter_cmd.split(" --in ")[0].split(" (")[0]

    # ---------------------------------------------------------------- acceptance criteria helpers
    def run_cmd(self, tk: str, pack_files: List[str] = (), own_files: List[str] = (), out: str = "retest", whole_pack: bool = False) -> Tuple[str, int]:
        """`aasinterop.run` for one tool over pack files and client files, and the number of runs it produces."""
        t = self.tools[tk]
        whole_pack = whole_pack or len(pack_files) > 12
        parts = [RUN] + (["--pack"] if whole_pack else ["--input %s/%s" % (PACK, f) for f in pack_files]) + ["--input %s" % shlex.quote(f) for f in own_files]
        parts += ["--tools", tk]
        if t["role"] == "client":
            parts += ["--client-tool", tk, shlex.quote(t["name"]), shlex.quote(t["version"]), shlex.quote(self.client_cmd)]
        parts += ["--out-dir", out]
        return " ".join(parts), (len(pack_manifest()) if whole_pack else len(pack_files)) + len(own_files)

    def cells_cmd(self, tk: str, feats: List[str]) -> str:
        code = 'import json,sys;m=json.load(open(sys.argv[1]));print({r["feature"]:r["cells"][%s]["status"] for r in m["features"] if r["feature"] in %s})' % (_pylit(tk), _pylit(list(feats)))
        return "python -c '%s' retest/pack-%s/matrix.json" % (code, tk)

    def expand(self, s: str) -> str:
        """Placeholders in annotation commands: {run}, {compare}, {pack}, {aascore_json}, {aascore_xml},
        {rerun_pack[:tool]} (the whole pack through the tool, default the client tool, into retest/pack-<tool>) and
        {cells[:tool]:feature,...} (print those matrix cells of that re-run)."""
        s = s.replace("{run}", RUN).replace("{compare}", RUN + " --compare-only").replace("{pack}", PACK)
        s = s.replace("{aascore_json}", AASCORE_JSON).replace("{aascore_xml}", AASCORE_XML)
        dflt = (self.client_tools or [None])[0]
        s = re.sub(r"\{rerun_pack(?::([\w.-]+))?\}", lambda m: self.run_cmd(m.group(1) or dflt, out="retest/pack-%s" % (m.group(1) or dflt), whole_pack=True)[0], s)
        s = re.sub(r"\{cells:(?:([\w.-]+):)?([\w,-]+)\}", lambda m: self.cells_cmd(m.group(1) or dflt, m.group(2).split(",")), s)
        if re.search(r"\{(run|compare|pack|aascore_\w+|rerun_pack[^}]*|cells[^}]*)\}", s):
            raise ValueError("unexpanded placeholder in acceptance command: %s" % s)
        return s

    def criteria(self, data, fallback: List[dict] = ()) -> List[dict]:
        return [criterion(a, self.expand) for a in (data or [])] or [dict(c) for c in fallback]

    def rerun_diffs(self, tk: str, key: str, files: List[str], own: List[str], rule: dict, check: str = None) -> dict:
        """Auditor re-run: the files of a difference finding through the tool; differences matching the finding remain 0."""
        m = rule or {}
        cmd, n = self.run_cmd(tk, files, own, "retest/%s" % key)
        cond = ['d["kind"]!="normalised"']
        if m.get("kinds"):
            cond.append('d["kind"] in %s' % _pylit(m["kinds"]))
        if m.get("features"):
            cond.append('d["feature"] in %s' % _pylit(m["features"]))
        if m.get("parts"):
            cond.append('(d.get("part") or "").rsplit(".",1)[-1] in %s' % _pylit(m["parts"]))
        if m.get("path_regex"):
            cond.append('re.search(%s,d["path"])' % _pylit(m["path_regex"]))
        code = ('import json,re,sys;r=json.load(open(sys.argv[1]));x=r["pack"]+r["inputs"];'
                'n=[d for i in x for d in i.get("differences",[]) if %s];b=[i["file"] for i in x if i["status"]=="rejected"];'
                'print(len(x),"runs;",len(n),"differences;",len(b),"rejected")' % " and ".join(cond))
        return {"check": check or "Auditor re-run: the files listed in this finding go through %s again and the oracle compares each export with its input; no difference of the kind this finding reports remains" % self.tools[tk]["name"],
                "method": "command", "command": "%s && python -c '%s' retest/%s/results.json" % (cmd, code, key),
                "expected": 'Prints "%d runs; 0 differences; 0 rejected" (exit 0).' % n}

    def rerun_runs(self, tk: str, key: str, files: List[str], own: List[str], rule: dict, check: str = None, reuse: bool = False) -> dict:
        """Auditor re-run for run-level findings (invalid output, rejection, false alarm): no listed file keeps that status.
        reuse: read the re-run of the previous criterion (same files, same out-dir) instead of running the tool again."""
        m = rule or {}
        cmd, n = self.run_cmd(tk, files, own, "retest/%s" % key)
        if m.get("verdict"):
            pred = 'i.get("tool_verdict")==%s' % _pylit(m["verdict"])
        else:
            pred = 'i["status"] in %s' % _pylit(m.get("statuses") or ["invalid-output", "rejected"])
            if m.get("reason_regex"):
                pred += ' and re.search(%s," ".join([i.get("reason") or ""]+(i.get("compare_notes") or [])+(i.get("messages") or [])))' % _pylit(m["reason_regex"])
        code = 'import json,re,sys;r=json.load(open(sys.argv[1]));x=r["pack"]+r["inputs"];print(len(x),"runs;",sorted(i["file"] for i in x if %s))' % pred
        if reuse:
            return {"check": check or "On the same re-run, no listed file is still reported as %s" % " / ".join(m.get("statuses") or ["invalid-output", "rejected"]),
                    "method": "command", "command": "python -c '%s' retest/%s/results.json" % (code, key), "expected": 'Prints "%d runs; []" (exit 0).' % n}
        return {"check": check or "Auditor re-run: the files listed in this finding go through %s again; none of them shows the problem this finding reports" % self.tools[tk]["name"],
                "method": "command", "command": "%s && python -c '%s' retest/%s/results.json" % (cmd, code, key),
                "expected": 'Prints "%d runs; []" (exit 0).' % n}

    def rerun_third_party(self, tks: List[str], key: str, files: List[str], check: str = None) -> dict:
        tools = sorted(tks)
        cmd = "%s %s --tools %s --out-dir retest/%s" % (RUN, " ".join("--input %s" % shlex.quote(f) for f in files), ",".join(tools), key)
        code = ('import json,sys;r=json.load(open(sys.argv[1]));x=r["inputs"];'
                'print(len(x),"runs;",sorted((i["file"],i["tool"],i["status"]) for i in x if i["status"] in ["rejected","lossy","invalid-output"]))')
        return {"check": check or "Auditor re-run: the corrected files (same names) go through %s again" % ", ".join(self.tools[t]["name"] for t in tools),
                "method": "command", "command": "%s && python -c '%s' retest/%s/results.json" % (cmd, code, key),
                "expected": 'Prints "%d runs; []" (exit 0): every file is preserved, preserved* (lexical only) or not applicable for each tool.' % (len(files) * len(tools))}

    def add(self, **f) -> dict:
        ev = {"our_decision": False}
        ev.update({k: v for k, v in f.pop("evidence").items() if v not in (None, "", [])})
        f["evidence"] = ev
        self.findings.append(f)
        return f

    # 1. client tool on the pack and on the client's files
    def client_tool(self):
        for tk in self.client_tools:
            tname = self.tools[tk]["name"]
            runs = [r for r in self.res.get("pack", []) if r["tool"] == tk]
            own = [r for r in self.res.get("inputs", []) if r["tool"] == tk]
            # (a) annotated groups over differences
            is_run_rule = lambda g: any(g.get("match", {}).get(k) for k in ("statuses", "verdict", "reason_regex"))  # noqa: E731
            rules = [g for g in self.ann.get("groups", []) if not is_run_rule(g)]
            grouped: Dict[str, List[Tuple[dict, dict]]] = {}
            generic: Dict[Tuple[str, str], List[Tuple[dict, dict]]] = {}
            for r in runs + own:
                for d in r.get("differences", []):
                    if d["kind"] == "normalised":
                        continue
                    rule = next((g for g in rules if rule_matches(g, tk, d)), None)
                    if rule:
                        grouped.setdefault(rule["key"], []).append((r, d))
                    else:
                        generic.setdefault((d["feature"], KIND_CLASS[d["kind"]]), []).append((r, d))
            # (b) run-level rules first: some merge into a difference group (their runs become evidence there)
            run_rules = [g for g in self.ann.get("groups", []) if is_run_rule(g)]
            claimed = set()
            merged: Dict[str, List[str]] = {}
            merged_rules: Dict[str, List[dict]] = {}
            standalone = []
            for g in run_rules:
                hits = [r for r in runs + own if run_matches(g, r) and (g.get("non_claiming") or id(r) not in claimed)]
                if not hits:
                    continue
                if not g.get("non_claiming"):
                    claimed.update(id(r) for r in hits)
                if g.get("merge_into"):
                    merged_rules.setdefault(g["merge_into"], []).append(g)
                    merged.setdefault(g["merge_into"], []).extend(sorted({"%s (%s): %s" % (r["file"], variant(r) if not r.get("input") else "your file", run_detail(r, g)) for r in hits}))
                else:
                    standalone.append((g, hits))
            for g in self.ann.get("groups", []):
                if g["key"] in grouped or g["key"] in merged:
                    self.client_group(tk, tname, g, grouped.get(g["key"], []), extra_rows=merged.get(g["key"], []), merged_rules=merged_rules.get(g["key"], []))
            for (feat, kc), items in sorted(generic.items()):
                self.client_group(tk, tname, None, items, feat=feat, kclass=kc)
            for g, hits in standalone:
                self.client_run_group(tk, tname, g, hits)
            rest_inv = [r for r in runs + own if r["status"] in ("invalid-output", "rejected") and id(r) not in claimed]
            if rest_inv:
                self.client_run_group(tk, tname, None, rest_inv)
            alarms = [r for r in runs + own if r.get("tool_verdict") == "invalid" and id(r) not in claimed]
            if alarms:
                self.client_run_group(tk, tname, {"key": "false-alarm", "generic_false_alarm": True}, alarms)

    def repro(self, tk: str, items: List[Tuple[dict, dict]] = None, runs: List[dict] = None) -> dict:
        files = sorted({r["file"] for r, _ in (items or [])} | {r["file"] for r in (runs or [])})
        pack_files = [f for f in files if f in {e["file"] for e in pack_manifest()}]
        first = pack_files[0] if pack_files else (files[0] if files else "?")
        steps = ["Take %s from the aas-interop test pack (pack/%s; it validates against the official schemas and aas-core)." % (first, first) if pack_files else "Take the client file %s." % first,
                 "Open it in %s through the documented import path and export it without edits (adapter: %s)." % (self.tools[tk]["name"], self.adapter_cmd),
                 "Compare input and export through the independent oracle: python -m aasinterop.run --compare-only <input> <export.aasx> (aas-core reads both; unordered lists are matched by identity)."]
        return {"environment": "%s %s; oracle aas-core3.0 %s / aas-core3.1 %s" % (self.tools[tk]["name"], self.tools[tk]["version"], self.tools.get("aas-core-3-0", {}).get("version", "?"), self.tools.get("aas-core-3-1", {}).get("version", "?")),
                "steps": steps, "artifacts": files[:12]}

    def client_group(self, tk: str, tname: str, g: Optional[dict], items: List[Tuple[dict, dict]], feat: str = None, kclass: str = None, extra_rows: List[str] = (),
                     merged_rules: List[dict] = ()):
        feat = feat or (items[0][1]["feature"] if items else (g or {}).get("match", {}).get("features", ["baseline"])[0])
        by_path: Dict[str, Tuple[dict, set, set]] = {}
        for r, d in items:
            key = (norm_path(d["path"]), d["kind"], (d.get("part") or "").rsplit(".", 1)[-1])
            e = by_path.setdefault(key, (d, set(), set()))
            (e[2] if r.get("input") else e[1]).add(variant(r) if not r.get("input") else r["file"])
        rows = []
        for (p, k, part), (d, vs, files) in sorted(by_path.items()):
            where = []
            if vs:
                where.append("pack: every variant" if len(vs) >= 6 else "pack " + ", ".join(sorted(vs)))
            if files:
                where.append("your files: " + ", ".join(sorted(files)))
            rows.append("%s (%s)" % (diff_line(d), "; ".join(where)))
        rows += ["output rejected by the oracle: %s" % x for x in extra_rows]
        own_files = sorted({r["file"] for r, _ in items if r.get("input")} | {x.split(" (")[0] for x in extra_rows if "(your file)" in x})
        title_feat = pack.FEATURES.get(feat, (feat,))[0]
        in_pack = {e["file"] for e in pack_manifest()}
        all_files = sorted({r["file"] for r, _ in items} | {x.split(" (")[0] for x in extra_rows})
        pfiles, ofiles = [f for f in all_files if f in in_pack], [f for f in all_files if f not in in_pack]
        key = g["key"] if g else "gen-%s-%s-%s" % (tk, feat, kclass)
        first_line = diff_line(items[0][1]) if items else ("output rejected by the oracle: " + extra_rows[0] if extra_rows else "")
        if g:
            title, sev, cat = g["title"], g.get("severity", "medium"), g.get("category", "data-loss")
            summary, impact = g["summary"], g["impact"]
            rec = g["fix"]
            ac = self.criteria(g.get("acceptance"))
            if g.get("rerun", True):
                if items:
                    ac.append(self.rerun_diffs(tk, key, pfiles, ofiles, g.get("match")))
                for mg in merged_rules:
                    ac.append(self.rerun_runs(tk, key, pfiles, ofiles, mg.get("match"), reuse=bool(items)))
            eff = g.get("effort") or effort("round-trip-data-loss", ["The loss happens in one mapping function of the import path"])
            affected = dict(g.get("affected", {}))
            rationale = g.get("cause")
            refs = g.get("references")
        else:
            verb = {"lost": "loses", "altered": "alters"}[kclass]
            title = "%s %s %s on open and export" % (tname.split(" (")[0], verb, title_feat.lower() if not title_feat[0].isupper() or feat.startswith(("lang", "eds")) else title_feat)
            sev = "high" if feat in ("shell-identity", "file") else "medium"
            cat = "data-loss"
            summary = "Opening a file in the tool and exporting it again %s %s." % ({"lost": "drops", "altered": "changes"}[kclass], title_feat.lower())
            impact = "Anyone who opens and re-saves a passport in the tool silently changes it; downstream consumers receive different data than the author wrote."
            rec = "Carry every attribute of this feature through the import mapping and both writers unchanged."
            ac = [{"check": "The aas-interop matrix row '%s' shows preserved for %s in all 3.0/3.1 JSON/XML/AASX variants" % (title_feat, tname), "method": "command",
                   "command": self.expand("{rerun_pack:%s} && {cells:%s:%s}" % (tk, tk, feat)),
                   "expected": "Prints {'%s': 'preserved'} ('normalised', shown as Preserved*, also passes: equal values written differently)." % feat},
                  {"check": "A regression test in the client's suite imports the pack documents of this feature and asserts the export equals the input through a conformant reader",
                   "method": "test", "expected": "The test passes for each of: %s." % (listing(pfiles, 12) or "the pack documents of '%s'" % title_feat)},
                  self.rerun_diffs(tk, key, pfiles, ofiles, {"features": [feat], "kinds": [k for k, c in KIND_CLASS.items() if c == kclass]})]
            eff = effort("round-trip-data-loss", ["The loss happens in one mapping function of the import path", "The pack documents serve as test fixtures"])
            affected = {"component": "%s: import (open) and export path" % tname}
            rationale = None
            refs = None
        if items:
            affected.setdefault("element_path", listing(sorted({norm_path(d["path"]) for _, d in items}), 6))
        if own_files:
            affected["file"] = listing(own_files, 6)
        rp = self.repro(tk, items, runs=[{"file": x.split(" (")[0]} for x in extra_rows])
        rp.update({"expected": (g or {}).get("expected") or "Every element and attribute of the input is present in the export with the same value (lexical differences of equal values are ignored), and the export is a valid AAS document.",
                   "actual": "%s; first: %s" % (plural(len(rows), "observation"), first_line[:240])})
        ev = {"reproduction": rp, "observed": listing(rows, 10), "rationale": rationale}
        if g and g.get("our_decision"):
            ev["our_decision"] = True
        f = self.add(id="", title=title, category=cat, severity=sev, verdict=(g or {}).get("verdict", "invalid"), area="interop", affected=affected,
                     plain_summary=summary, evidence=ev, impact=impact, recommendation=rec, acceptance_criteria=ac, effort=eff)
        if refs:
            f["references"] = refs
        if g and g.get("phase"):
            f["phase"] = g["phase"]
        f["_key"] = key
        f["_related"] = (g or {}).get("related", [])

    def client_run_group(self, tk: str, tname: str, g: Optional[dict], runs: List[dict]):
        key = (g or {}).get("key", "gen-run-%s" % tk)
        in_pack = {e["file"] for e in pack_manifest()}
        rfiles = sorted({r["file"] for r in runs})
        pfiles, ofiles = [f for f in rfiles if f in in_pack], [f for f in rfiles if f not in in_pack]
        rows = sorted({"%s (%s): %s" % (r["file"], variant(r) if not r.get("input") else "your file",
                                         "; ".join(r.get("tool_verdict_messages", [])[:2]) if (g and (g.get("generic_false_alarm") or g.get("match", {}).get("verdict"))) else run_detail(r, g)) for r in runs})
        if g and not g.get("generic_false_alarm"):
            title, sev, cat, summary, impact = g["title"], g.get("severity", "high"), g.get("category", "error"), g["summary"], g["impact"]
            rec = g["fix"]
            ac = self.criteria(g.get("acceptance"))
            if g.get("rerun", True):
                ac.append(self.rerun_runs(tk, key, pfiles, ofiles, g.get("match")))
            eff = g.get("effort") or effort("serializer-divergence", ["One writer function produces the shape"])
            affected = dict(g.get("affected", {}))
            rationale = g.get("cause")
        elif g:  # generic false alarm
            title, sev, cat = "%s reports valid files as invalid on import" % tname.split(" (")[0], "low", "error"
            summary = "The tool tells its user that conformant files are invalid."
            impact = "Users distrust or discard valid files from other tools; support effort."
            rec = "Accept every serialisation Part 5 allows before reporting an error."
            ac = [self.rerun_runs(tk, key, pfiles, ofiles, {"verdict": "invalid"}, check="Importing the listed pack files reports no error"),
                  {"check": "A regression test imports them and asserts a valid verdict", "method": "test", "expected": "The test passes for each of: %s." % listing(rfiles, 12)}]
            eff = effort("validator-rule-fix", ["One import check produces the message"])
            affected = {"component": "%s: import validation" % tname}
            rationale = None
        else:
            title, sev, cat = "%s writes exports a conformant reader cannot read" % tname.split(" (")[0], "high", "error"
            summary = "Some exports are not valid AAS documents."
            impact = "Consumers reject the exported packages or parts of them."
            rec = "Fix the writer for the listed features and validate every export with the official schema before writing it."
            ac = [self.rerun_runs(tk, key, pfiles, ofiles, {"statuses": ["invalid-output"]}, check="The aas-interop run shows no 'writes invalid output' for %s" % tname),
                  {"check": "Every exported spec part passes aas-core verification", "method": "validator",
                   "command": 'for f in exports/*.aasx; do unzip -p "$f" "aasx/*.json" > part.json && %s part.json || exit 1; unzip -p "$f" "aasx/*.xml" > part.xml && %s part.xml || exit 1; done' % (AASCORE_JSON, AASCORE_XML),
                   "expected": 'Prints "0 errors" for the JSON and the XML part of every export; exit 0.'},
                  {"check": "The XML spec part of every export validates against the official schema (%s)" % XSD_NOTE, "method": "schema",
                   "command": 'for f in exports/*.aasx; do unzip -p "$f" "aasx/*.xml" > part.xml && xmllint --noout --schema AAS.xsd part.xml || exit 1; done',
                   "expected": 'xmllint prints "part.xml validates" for every export; exit 0.'}]
            eff = effort("serializer-divergence", ["One writer function per serialisation"])
            affected = {"component": "%s: export writers" % tname}
            rationale = None
        affected.setdefault("file", listing(sorted({r["file"] for r in runs}), 8))
        rp = self.repro(tk, runs=runs)
        rp.update({"expected": g.get("expected", "The tool opens the file without an error and writes an export that the oracle reads and verifies.") if g else "The tool opens the file without an error and writes an export that the oracle reads and verifies.",
                   "actual": rows[0][:300]})
        ev = {"reproduction": rp, "observed": listing(rows, 12), "rationale": rationale}
        if g and g.get("our_decision"):
            ev["our_decision"] = True
        f = self.add(id="", title=title, category=cat, severity=sev, verdict=(g or {}).get("verdict", "valid" if (g or {}).get("our_decision") else "invalid"), area="interop", affected=affected, plain_summary=summary,
                     evidence=ev, impact=impact, recommendation=rec, acceptance_criteria=ac, effort=eff)
        if g and g.get("references"):
            f["references"] = g["references"]
        f["_key"] = key
        f["_related"] = (g or {}).get("related", [])

    # 2. third-party tools on the client's files
    def third_party(self):
        runs = [r for r in self.res.get("inputs", []) if self.tools[r["tool"]]["role"] in ("advisory",) and r["status"] in ("rejected", "lossy", "invalid-output")]
        claimed = set()
        for g in self.ann.get("third_party", []):
            hits = [r for r in runs if run_matches(g, r)]
            if not hits:
                continue
            claimed.update(id(r) for r in hits)
            tools = sorted({self.tools[r["tool"]]["name"] for r in hits})
            rows = sorted({"%s with %s: %s%s" % (r["file"], self.tools[r["tool"]]["name"], STATUS_TEXT[r["status"]], (" (%s)" % "; ".join(([r.get("reason")] if r.get("reason") else []) + [m[:140] for m in r.get("messages", [])[:2]])) if (r.get("reason") or r.get("messages")) else "") for r in hits})
            rp = {"environment": "; ".join(tool_label(self.tools[k]) for k in sorted({r["tool"] for r in hits})),
                  "steps": g.get("steps") or ["Read each listed file with the tool's documented reader (default settings) and write it back.", "Compare with the input through aas-core (python -m aasinterop.run --compare-only)."],
                  "expected": g.get("expected", "The tool reads every shell, submodel and concept description of the file."), "actual": rows[0][:300], "artifacts": sorted({r["file"] for r in hits})}
            rec = g["fix"]
            ac = self.criteria(g.get("acceptance"))
            if g.get("rerun", True):
                ac.append(self.rerun_third_party(sorted({r["tool"] for r in hits}), g["key"], sorted({r["file"] for r in hits})))
            ev = {"reproduction": rp, "observed": listing(rows, 12), "rationale": g.get("cause"), "citations": g.get("citations")}
            if g.get("our_decision"):
                ev["our_decision"] = True
            f = self.add(id="", title=g["title"], category=g.get("category", "data-loss"), severity=g.get("severity", "high"), verdict=g.get("verdict", "invalid"), area="interop",
                         affected=dict(g.get("affected", {}), file=listing(sorted({r["file"] for r in hits}), 8)), plain_summary=g["summary"], evidence=ev,
                         impact=g["impact"], recommendation=rec, acceptance_criteria=ac, effort=g.get("effort") or effort("package-structure-fix", ["One packaging function writes the relationships and content types"]))
            if g.get("references"):
                f["references"] = g["references"]
            f["_key"], f["_related"] = g["key"], g.get("related", [])
        rest: Dict[Tuple[str, str], List[dict]] = {}
        for r in runs:
            if id(r) not in claimed:
                rest.setdefault((r["tool"], r["status"]), []).append(r)
        for (tk, st), hits in sorted(rest.items()):
            t = self.tools[tk]
            rows = sorted({"%s: %s" % (r["file"], (r.get("reason") or listing([diff_line(d) for d in r.get("differences", []) if d["kind"] != "normalised"], 4))[:300]) for r in hits})
            self.add(id="", title="%s: your files are %s" % (t["name"], STATUS_TEXT[st]), category="data-loss", severity="medium", verdict="unverified", area="interop",
                     affected={"file": listing(sorted({r["file"] for r in hits}), 8), "component": t["name"]},
                     plain_summary="A widely used AAS tool does not handle these files completely; the cause is not yet attributed.",
                     evidence={"observed": listing(rows, 10), "unverified_reason": "The engine found the difference but no root cause was attributed (client file or tool limitation); it needs an analyst's review before it is reported as a defect."},
                     impact="Partners using this tool may receive incomplete data.", recommendation="Attribute the cause with a minimal reproduction, then fix the side that is wrong.",
                     acceptance_criteria=[self.rerun_third_party([tk], "gen-tp-%s-%s" % (tk, st), sorted({r["file"] for r in hits}), check="The tool round-trips the files with status preserved in the aas-interop run")],
                     effort=effort("investigation", ["The tool's log messages identify the element"]))["_key"] = "gen-tp-%s-%s" % (tk, st)

    # 3. matrix limitations on features the client's files use
    def limitations(self):
        if not self.matrix:
            return
        used, used_revs = {}, {}
        consolidated: Dict[str, dict] = {}
        for name, info in (self.res.get("input_files") or {}).items():
            for f in info.get("features", []):
                used.setdefault(f, []).append(name)
                used_revs.setdefault(f, set()).add(info.get("revision") or "3.1")
        for row in self.matrix["features"]:
            f = row["feature"]
            if f == "baseline" or f not in used:
                continue
            for tk, cell in row["cells"].items():
                t = self.tools.get(tk)
                if not t or t["role"] != "advisory" or t["kind"] == "manual" or cell["status"] not in ("lossy", "invalid-output", "rejected"):
                    continue
                if any([f, tk] in g.get("suppress_limitations", []) for g in self.ann.get("third_party", [])):
                    continue
                revs = used_revs.get(f, set())
                bad = {v: x for v, x in cell["variants"].items() if x["status"] in ("lossy", "invalid-output", "rejected") and v.split("/")[0] in revs}
                if not bad:
                    continue
                rows = []
                for v, x in sorted(bad.items()):
                    det = "; ".join([diff_line(d) for d in x["differences"][:3]] + x.get("notes", [])[:2]) or (x.get("reason") or "")
                    rows.append("pack %s %s: %s%s" % (f, v, STATUS_TEXT[x["status"]], (" (%s)" % det[:260]) if det else ""))
                cons = next((n for n in self.ann.get("tool_limitations", []) if n.get("tool") == tk), None)
                if cons is not None:
                    # one consolidated finding for the tool (annotation tool_limitations): emitted after the loop
                    for v, x in sorted(bad.items()):
                        det = "; ".join([diff_line(d) for d in x["differences"][:2]] + x.get("notes", [])[:1]) or (x.get("reason") or "")
                        consolidated.setdefault(tk, {"files": set(), "rows": []})
                        consolidated[tk]["files"].update(used[f])
                        consolidated[tk]["rows"].append("pack %s %s: %s%s" % (f, v, STATUS_TEXT[x["status"]], (" (%s)" % det[:200]) if det else ""))
                    continue
                note = next((n for n in self.ann.get("limitations", []) if n.get("feature") == f and n.get("tool") == tk), {})
                ac = self.criteria(note.get("acceptance"), fallback=[
                    {"check": "The aas-interop matrix cell '%s' for %s reads preserved after a tool upgrade" % (pack.FEATURES[f][0], t["name"]), "method": "command",
                     "command": self.expand("{rerun_pack:%s} && {cells:%s:%s}" % (tk, tk, f)),
                     "expected": "Prints {'%s': 'preserved'} (or 'normalised') with the upgraded tool; until the maintainers ship a fix, the next criterion alone closes the finding." % f},
                    {"check": "Partner guidance for this limitation is published", "method": "review",
                     "expected": "A published note names %s, the feature '%s', the affected variants (%s) and the workaround, and the partner documentation links to it." % (t["name"], pack.FEATURES[f][0], ", ".join(sorted(bad)))}])
                self.add(id="", title="%s: %s %s (tool limitation, relevant to your files)" % (t["name"], pack.FEATURES[f][0], STATUS_TEXT[cell["status"]]),
                         category="improvement", severity=note.get("severity", "low"), verdict="valid", area="interop",
                         affected={"file": listing(sorted(used[f]), 6), "component": t["name"]},
                         plain_summary="A third-party tool does not handle a feature your files use; your files are not at fault.",
                         evidence={"observed": listing(rows, 8), "rationale": note.get("cause") or "Found on the conformant test pack documents of this feature (validated with aas-audit), so the limitation is in the tool, not in the files."},
                         impact=note.get("impact", "Partners processing your files with this tool may lose or corrupt this part of the data."),
                         recommendation=note.get("fix") or "Tell partners which serialisation to use with this tool, or avoid the construct where an equivalent exists; report the limitation to the tool's maintainers with the pack document as the reproduction.",
                         acceptance_criteria=ac,
                         effort=effort("investigation", ["Guidance for partners fits on one page", "No change to the client's files is needed"], 0.5, 2))["_key"] = "lim-%s-%s" % (f, tk)

        for tk, c in sorted(consolidated.items()):
            t = self.tools[tk]
            n = next(x for x in self.ann.get("tool_limitations", []) if x.get("tool") == tk)
            ev = {"observed": listing(n.get("observed_head", []) + c["rows"], 14), "rationale": n["cause"]}
            if n.get("citations"):
                ev["citations"] = n["citations"]
            self.add(id="", title=n["title"], category=n.get("category", "improvement"), severity=n.get("severity", "low"), verdict="valid", area="interop",
                     affected={"file": listing(sorted(c["files"]), 6), "component": t["name"]},
                     plain_summary=n.get("summary", "A third-party tool does not handle features your files use; your files are not at fault."),
                     evidence=ev, impact=n["impact"], recommendation=n["fix"], acceptance_criteria=self.criteria(n.get("acceptance")),
                     effort=n.get("effort") or effort("investigation", ["Guidance for partners fits on one page", "No change to the client's files is needed"], 0.5, 2))["_key"] = "lim-all-%s" % tk

    # 4. tools that could not run
    def unverified(self):
        for tk, t in sorted(self.tools.items()):
            if t.get("available"):
                continue
            self.add(id="", title="%s was not tested" % t["name"], category="improvement", severity="low", verdict="unverified", area="interop",
                     affected={"component": t["name"]}, plain_summary="One of the tools your partners may use could not be run in this audit; its behaviour on your files is unknown.",
                     evidence={"unverified_reason": t.get("unavailable_reason") or "not available", "rationale": t.get("notes")},
                     impact="Unknown: the tool may accept, reject or silently change your files.",
                     recommendation="Run the same test pack and your files through the tool. Procedure: %s" % t.get("manual_procedure", ""),
                     acceptance_criteria=[
                         {"check": "A results file per pack document classifies the tool as preserved / lossy / rejected per feature", "method": "command",
                          "command": 'mkdir -p cmp && for f in %s/*.aasx; do n=$(basename "$f"); %s --compare-only "$f" "saved/$n" > "cmp/$n.json"; done' % (PACK, RUN),
                          "expected": "cmp/ holds one JSON per pack .aasx (%d files) whose \"status\" is preserved, normalised, lossy, invalid-output or rejected; a package the tool could not open is recorded as rejected with the tool's error text." % len([e for e in pack_manifest() if e["format"] == "aasx"])},
                         {"check": "The matrix column for the tool is filled", "method": "manual",
                          "expected": "Every one of the %d feature rows of matrix.json has a status other than 'unverified' in the column of %s, each traceable to a cmp/<file>.json." % (len(pack.ORDER), t["name"])}],
                     effort=effort("investigation", ["A machine where the tool runs is available", "The pack and the comparison command are reused unchanged"], 2, 4))["_key"] = "unv-%s" % tk

    def finalize(self) -> List[dict]:
        order = {s: i for i, s in enumerate(SEV)}
        self.findings.sort(key=lambda f: (order[f["severity"]], {"invalid": 0, "valid": 1, "unverified": 2}[f["verdict"]], f["_key"]))
        ids = {}
        for i, f in enumerate(self.findings, 1):
            f["id"] = "IO-%02d" % i
            ids[f["_key"]] = f["id"]
        out = []
        for f in self.findings:
            rel = [ids[k] for k in f.pop("_related", []) if k in ids and ids[k] != f["id"]]
            if rel:
                f["related"] = rel
            f.pop("_key")
            out.append({"id": f.pop("id"), **f})
        return out

    def scorecard(self) -> dict:
        v = i = u = 0
        for r in self.res.get("inputs", []) + [r for r in self.res.get("pack", []) if self.tools[r["tool"]]["role"] == "client"]:
            if r["status"] in ("preserved", "normalised", "accepted"):
                v += 1
            elif r["status"] in ("lossy", "rejected", "invalid-output"):
                i += 1
            elif r["status"] == "unverified":
                u += 1
        return {"areas": [{"area": "interop", "checks_valid": v, "checks_invalid": i, "checks_unverified": u,
                           "basis": "Per (document, tool) run: your files through every tool, and the test pack through your own tool; not-applicable combinations (a revision the tool does not implement) are not counted"}]}


def pack_manifest() -> List[dict]:
    return json.load(open(os.path.join(pack.DEFAULT_OUT, "manifest.json")))["files"]


def engagement(res: dict, matrix: Optional[dict], ann: dict, client: str, date: str, eid: Optional[str], auditor: Optional[str]) -> dict:
    tools = []
    for t in res["tools"]:
        notes = t.get("notes", "")
        if not t.get("available"):
            notes = "Not run: %s. %s" % (t.get("unavailable_reason"), notes)
        tools.append({"name": t["name"], "version": t["version"], "role": t["role"], "notes": notes.strip()})
    tools.append({"name": "aas-interop (test pack, adapters, semantic comparator)", "version": "1.0.0 (pack %s)" % (matrix or {}).get("pack_version", "1.0.0"), "role": "auditor",
                  "notes": "Pack: %d documents (%d features x AAS 3.0/3.1 x JSON/XML/AASX), validated with aas-audit (0 invalid)" % (len(pack_manifest()), len(pack.ORDER))})
    files = res.get("input_files") or {}
    revs = [{"artifact": n, "revision": i.get("revision") or "unknown", "detected_by": "XML namespace of the root element (anchored)" if i.get("format") in ("xml", "aasx") else "JSON: default 3.1 (no namespace)",
             "rules_applied": "Read with aas-core %s; tools compared against that reading" % (i.get("revision") or "3.1")} for n, i in sorted(files.items())] or \
           [{"artifact": "aas-interop test pack", "revision": "3.0 and 3.1", "detected_by": "pack manifest"}]
    in_scope = ["%s (%s)" % (n, {"aasx": "AASX package", "json": "AAS JSON", "xml": "AAS XML"}[i["format"]]) for n, i in sorted(files.items())]
    in_scope.append("The aas-interop test pack through every tool, including the client's own tool")
    return {
        "id": eid or "IO-%s-%s" % (date.replace("-", ""), re.sub(r"[^A-Z0-9]+", "-", client.upper()).strip("-")),
        "title": ann.get("title", "AAS interoperability assessment"),
        "client": {"name": client}, "date": date, "period": {"from": date, "to": date},
        "auditor": {"name": auditor or "Independent AAS/DPP review"}, "report_version": "1.0", "language": "en",
        "confidentiality": "Confidential. Prepared for %s only." % client,
        "scope": {"summary": ann.get("scope_summary", "What widely used AAS tools accept, reject or silently lose when your AAS files pass through them, and what your own tool does to files from others."),
                  "in_scope": in_scope,
                  "out_of_scope": ann.get("out_of_scope", ["Conformance of the files themselves (see the AAS file audit)", "Online services (no client file is uploaded anywhere)", "Tools that could not run on the audit machine (listed as not verified)"]),
                  "artifacts": [{"name": n, "kind": {"aasx": "AASX package", "json": "AAS JSON", "xml": "AAS XML"}[i["format"]], "sha256": i["sha256"]} for n, i in sorted(files.items())] + ann.get("extra_artifacts", [])},
        "tools": tools, "metamodel_revisions": revs,
        "method": [
            "Interop test pack: one small document per tricky feature (all 13 SubmodelElement types, nested collections and lists, multi-language texts, Range, Blob, File with a supplementary part, reference chains, Entity statements, qualifiers, extensions, IEC 61360 data specifications with value lists, ConceptDescriptions, several shells, package variants), each in AAS 3.0 and 3.1 as JSON, XML and AASX; every document validates against the official schemas and aas-core (proven with aas-audit).",
            "Each document and each client file goes through each tool the way an application uses it: load, then write back in the same serialisation without edits; check-only tools only load.",
            "Independent oracle: input and output are read with aas-core of their revision and compared semantically: identifiables by id, elements by idShort, language strings by language, qualifiers by type; SubmodelElementList order is kept. Equal values written differently (1 vs 1.0, Z vs +00:00), metamodel defaults and empty structures count as preserved. Supplementary files and the thumbnail must survive byte for byte.",
            "Statuses: preserved, lossy (each lost, altered or invented item listed), writes invalid output (the oracle cannot read the output or it violates the metamodel), rejected (fails or silently reads nothing), not applicable (revision the tool does not implement, confirmed by the baseline document), not verified (tool not runnable here).",
            "Every lossy or rejected result was re-checked before reporting: false positives from defaults, lexical forms and ordering are excluded by the comparator; root causes are attributed to the client's file, the client's tool or the third-party tool, and each finding says which side must change.",
            "Client tool: driven through its own import and export code from a read-only copy of the source; it is examined, never the judge.",
        ],
        "data_handling": {"storage": "Client files were read in place from the client folder on the auditor's machine; outputs of the tools stayed in the same private folder.",
                          "retention": "Kept for the engagement and the retest, then deleted on request.", "deletion": "On request or 90 days after delivery.",
                          "third_parties": "No upload to any online service; all tools ran locally and offline."},
        "limitations": ann.get("limitations_text", []) + [
            "Tools are tested in the versions listed; other versions can behave differently.",
            "Third-party tools that could not run on the audit machine are reported as not verified, never as compatible.",
            "The client tool is exercised through its code path for 'open and export without edits'; interactive edits, other export paths and server persistence are out of scope unless listed.",
        ],
    }


GLOSSARY = [
    {"term": "Round trip", "definition": "Loading a document into a tool and writing it back without edits; anything that changes is a loss or an alteration."},
    {"term": "Preserved", "definition": "Every element and attribute survives the round trip (values written differently but equal, such as 1 and 1.0, count as preserved)."},
    {"term": "Lossy", "definition": "Something is lost, altered or invented between input and output; each item is listed in the finding."},
    {"term": "Writes invalid output", "definition": "The tool's output cannot be read by a conformant reader or violates the metamodel."},
    {"term": "Rejected", "definition": "The tool fails to load the document, or reports success while reading nothing."},
    {"term": "Not applicable", "definition": "The tool does not implement this metamodel revision; confirmed by a minimal baseline document."},
    {"term": "Interop test pack", "definition": "Small conformant AAS documents, one per tricky feature, in AAS 3.0 and 3.1 as JSON, XML and AASX, used as a reproducible yardstick for any tool."},
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", required=True)
    ap.add_argument("--matrix")
    ap.add_argument("--annotations")
    ap.add_argument("--client", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--engagement-id")
    ap.add_argument("--auditor")
    a = ap.parse_args(argv)
    res = json.load(open(a.results))
    matrix = json.load(open(a.matrix)) if a.matrix and os.path.exists(a.matrix) else None
    ann = json.load(open(a.annotations)) if a.annotations else {}
    b = Builder(res, matrix, ann, a.client)
    b.client_tool()
    b.third_party()
    b.limitations()
    b.unverified()
    doc = {"schema_version": "1.0", "engagement": engagement(res, matrix, ann, a.client, a.date, a.engagement_id, a.auditor),
           "findings": b.finalize(), "scorecard": b.scorecard(), "glossary": GLOSSARY + ann.get("glossary", [])}
    json.dump(doc, open(a.out, "w"), indent=1, ensure_ascii=False)
    print("findings: %d -> %s" % (len(doc["findings"]), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
