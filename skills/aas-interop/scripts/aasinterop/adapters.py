"""Tool adapters: each one loads a document the way the tool does and, when the tool can write, writes it back.

A tool returns a RunResult; it never judges the document (the comparison against the input is done by the engine
with the independent oracle). Kinds:
    roundtrip  load + write back (aas-core, BaSyx Python SDK, a client tool's import -> export path)
    check      load/validate only, nothing written (aas-test-engines)
    manual     cannot run here (desktop GUI, missing container runtime): always UNVERIFIED, with the reason and the
               manual procedure
"""
from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import subprocess
import zipfile
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))


class RunResult:
    def __init__(self, ok: bool, outputs: Optional[List[Tuple[str, str]]] = None, messages: Optional[List[str]] = None,
                 tool_verdict: Optional[bool] = None, tool_verdict_messages: Optional[List[str]] = None,
                 export_blocked: bool = False, notes: Optional[List[str]] = None, error: Optional[str] = None):
        self.ok = ok                                   # the tool loaded the document without failing
        self.outputs = outputs or []                   # [(path, format json|xml|aasx)]
        self.messages = messages or []                 # what the tool logged or reported while loading/writing
        self.tool_verdict = tool_verdict               # the tool's OWN validity verdict on import, when it has one
        self.tool_verdict_messages = tool_verdict_messages or []
        self.export_blocked = export_blocked           # the tool refused to write (for example a failing export gate)
        self.notes = notes or []
        self.error = error


class Tool:
    key = "tool"
    name = "Tool"
    version = "unknown"
    role = "advisory"        # service-report tool role: oracle | advisory | auditor | client
    kind = "roundtrip"
    revisions: Tuple[str, ...] = ("3.0", "3.1")
    formats: Tuple[str, ...] = ("json", "xml", "aasx")
    notes = ""
    manual_procedure = ""
    column: Optional[str] = None   # matrix column label; tools sharing one are merged (e.g. the two aas-core SDKs)

    def available(self) -> Tuple[bool, str]:
        return True, ""

    def not_applicable(self, rev: str, fmt: str) -> Optional[str]:
        """A reason when the tool, by design, does not handle this revision/format (declared, not discovered)."""
        if fmt not in self.formats:
            return "%s does not read or write %s" % (self.name, {"aasx": "AASX packages", "json": "AAS JSON", "xml": "AAS XML"}[fmt])
        return None

    def run(self, path: str, fmt: str, rev: str, spec_parts: List[str], workdir: str) -> RunResult:
        raise NotImplementedError

    def describe(self) -> dict:
        d = {"key": self.key, "name": self.name, "version": self.version, "role": self.role, "kind": self.kind, "notes": self.notes,
             "manual_procedure": self.manual_procedure}
        if self.column:
            d["column"] = self.column
        return d


# ------------------------------------------------------------------ aas-core (reference reader/writer)
class AasCore(Tool):
    kind = "roundtrip"
    role = "oracle"
    formats = ("json", "xml")

    def __init__(self, rev: str):
        self.rev = rev
        self.revisions = (rev,)
        self.key = "aas-core-%s" % rev.replace(".", "-")
        dist = "aas-core3.0" if rev == "3.0" else "aas-core3.1"
        self.name = "aas-core%s (Python)" % rev
        self.version = _dist_version(dist)
        self.column = "aas-core 3.0 / 3.1 (reference)"
        self.notes = "Reference SDK generated from aas-core-meta for metamodel %s; reads and writes XML and JSON, no AASX packaging. Also the oracle that reads every output." % rev

    def not_applicable(self, rev, fmt):
        if fmt == "aasx":
            return "aas-core has no AASX package support (XML and JSON only)"
        return None

    def run(self, path, fmt, rev, spec_parts, workdir):
        from . import canon
        J, X = canon.sdk(self.rev)
        data = open(path, "rb").read()
        out = os.path.join(workdir, "out." + ("aas.json" if fmt == "json" else "aas.xml"))
        try:
            if fmt == "json":
                env = J.environment_from_jsonable(json.loads(data.decode("utf-8-sig")))
                open(out, "w", encoding="utf-8").write(json.dumps(J.to_jsonable(env), indent=1, ensure_ascii=False))
            else:
                env = X.from_str(data.decode("utf-8-sig"))
                open(out, "w", encoding="utf-8").write(X.to_str(env))
        except Exception as e:  # noqa: BLE001
            return RunResult(False, error="%s: %s" % (type(e).__name__, str(e)[:400]))
        return RunResult(True, [(out, fmt)])


# ------------------------------------------------------------------ Eclipse BaSyx Python SDK (subprocess, own venv)
class Basyx(Tool):
    kind = "roundtrip"

    def __init__(self, venv: str, metamodel: str):
        self.venv = venv
        self.python = os.path.join(SKILL, venv, "bin", "python")
        self.metamodel = metamodel
        self.version = self._version()
        self.key = "basyx-python-%s" % (self.version.split(".")[0] if self.version[0].isdigit() else venv)
        self.name = "Eclipse BaSyx Python SDK %s" % self.version
        self.notes = ("Implements metamodel %s (XML namespace https://admin-shell.io/aas/%s); run in default failsafe mode, as an "
                      "application gets it: what the SDK cannot read is logged and skipped. AASX written with write_all_aas_objects "
                      "(every object, not only the ones a shell references)." % (metamodel, metamodel.replace(".", "/")))

    def _version(self) -> str:
        if not os.path.exists(self.python):
            return "not installed"
        try:
            r = subprocess.run([self.python, "-I", "-c", "from importlib.metadata import version; print(version('basyx-python-sdk'))"],
                               capture_output=True, text=True, timeout=60)
            return r.stdout.strip() or "unknown"
        except Exception:  # noqa: BLE001
            return "unknown"

    def available(self):
        if not os.path.exists(self.python):
            return False, "local venv %s not found (setup: see SKILL.md)" % self.venv
        return True, ""

    def not_applicable(self, rev, fmt):
        if fmt in ("xml", "aasx") and rev != self.metamodel:
            return "%s implements metamodel %s only; an AAS %s XML namespace is not read (JSON carries no namespace and is attempted)" % (self.name, self.metamodel, rev)
        return super().not_applicable(rev, fmt)

    def run(self, path, fmt, rev, spec_parts, workdir):
        ext = {"json": "aas.json", "xml": "aas.xml", "aasx": "aasx"}[fmt]
        out = os.path.join(workdir, "out." + ext)
        cmd = [self.python, "-I", os.path.join(SKILL, "scripts", "basyx_rt.py"), "--in", path, "--fmt", fmt, "--out", out]
        if fmt == "aasx":
            cmd += ["--spec", "json" if spec_parts == ["json"] else "xml"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            res = json.loads(r.stdout.strip().splitlines()[-1])
        except Exception as e:  # noqa: BLE001
            return RunResult(False, error="adapter failure: %s" % e)
        msgs = res.get("messages", [])
        if not res.get("ok"):
            return RunResult(False, messages=msgs, error=res.get("error"))
        return RunResult(True, [(out, fmt)], messages=msgs, notes=["objects read: %s" % res.get("objects")])


# ------------------------------------------------------------------ aas-test-engines (check only)
class TestEngines(Tool):
    kind = "check"
    role = "advisory"

    def __init__(self):
        self.key = "aas-test-engines"
        self.version = _dist_version("aas-test-engines")
        self.name = "aas-test-engines %s" % self.version
        self.notes = "IDTA test engine, file checks for metamodel 3.0.1 only: authoritative for 3.0 files, advisory for 3.1. Check only: nothing is written, so it can accept or reject, never lose data."

    def not_applicable(self, rev, fmt):
        if rev != "3.0" and fmt in ("xml", "aasx"):
            return "aas-test-engines %s checks metamodel 3.0 only; an AAS %s XML namespace is outside its scope" % (self.version, rev)
        return None

    def run(self, path, fmt, rev, spec_parts, workdir):
        from aas_test_engines import file as ATE
        try:
            with open(path, "rb") as fb:
                if fmt == "aasx":
                    res = ATE.check_aasx_data(zipfile.ZipFile(fb))
                elif fmt == "json":
                    res = ATE.check_json_file(io.StringIO(fb.read().decode("utf-8-sig")))
                else:
                    res = ATE.check_xml_file(io.StringIO(fb.read().decode("utf-8-sig")))
        except Exception as e:  # noqa: BLE001
            return RunResult(False, error="%s: %s" % (type(e).__name__, str(e)[:300]))
        msgs = _leaves(res, [])
        return RunResult(res.ok(), messages=msgs[:30], error=None if res.ok() else (msgs[0] if msgs else "check failed"))


def _leaves(r, out):
    if not r.sub_results and not r.ok():
        out.append(str(r.message)[:300])
    for s in r.sub_results:
        _leaves(s, out)
    return out


# ------------------------------------------------------------------ a client's own tool (external command)
class External(Tool):
    """A client tool driven through an adapter command that follows the contract:
         <cmd> --in <file> --out-dir <dir>  ->  <dir>/result.json
         {opened, import_valid, import_messages[], export_blocked, export_messages[], outputs:[{path, format}], notes[], tool:{name, version}}
    """
    kind = "roundtrip"
    role = "client"

    def __init__(self, key: str, name: str, version: str, command: str, notes: str = "", formats=("json", "xml", "aasx")):
        self.key, self.name, self.version, self.command, self.formats = key, name, version, command, tuple(formats)
        self.notes = notes or "The client's own tool, driven through its import and export path. Examined, never the judge."

    def run(self, path, fmt, rev, spec_parts, workdir):
        cmd = shlex.split(self.command) + ["--in", path, "--out-dir", workdir]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            res = json.load(open(os.path.join(workdir, "result.json")))
        except Exception as e:  # noqa: BLE001
            return RunResult(False, error="adapter failure: %s" % e)
        notes = list(res.get("notes", []))
        if not res.get("opened"):
            return RunResult(False, messages=res.get("import_messages", []), tool_verdict=res.get("import_valid"),
                             tool_verdict_messages=res.get("import_messages", []), notes=notes,
                             error="; ".join(res.get("import_messages", [])[:3]) or "the tool did not open the file")
        outs = [(o["path"], o["format"]) for o in res.get("outputs", [])]
        return RunResult(True, outs, messages=res.get("export_messages", []), tool_verdict=res.get("import_valid"),
                         tool_verdict_messages=res.get("import_messages", []), export_blocked=bool(res.get("export_blocked")), notes=notes,
                         error=None if outs else "no export produced")


# ------------------------------------------------------------------ tools that cannot run here
class BasyxServer(Tool):
    """Eclipse BaSyx Java AAS Environment driven over its HTTP API (IDTA-01002 repositories + the BaSyx /upload and
    /serialization endpoints, validated against the image's /v3/api-docs). Runs only when a server answers at
    $AAS_INTEROP_BASYX_URL (default http://localhost:8081); the skill never starts or pulls a container itself (see
    references/tools.md for the docker run / stop commands). Per document: empty the server, POST /upload (the file,
    multipart), list the shells and submodels it now holds, GET /serialization (AASX, concept descriptions included)
    and hand the package to the comparator. A rejected upload, or an upload that leaves the server empty, is
    "rejected"."""
    kind = "roundtrip"
    role = "advisory"
    key = "basyx-java-server"
    name = "Eclipse BaSyx Java AAS Environment (server)"
    image = os.environ.get("AAS_INTEROP_BASYX_IMAGE", "eclipsebasyx/aas-environment:2.0.0-SNAPSHOT")
    manual_procedure = ("docker run --rm -d --name aas-interop-basyx -p 8081:8081 %s; check GET /v3/api-docs lists /upload and "
                        "/serialization; run the pack with --tools basyx-java-server (AAS_INTEROP_BASYX_URL=http://localhost:8081); "
                        "docker stop aas-interop-basyx." % image)
    PKG = "application/asset-administration-shell-package+xml"

    def __init__(self):
        self.url = os.environ.get("AAS_INTEROP_BASYX_URL", "http://localhost:8081").rstrip("/")
        self.version = os.environ.get("AAS_INTEROP_BASYX_VERSION", "not run")
        self.notes = "Reference server of the Eclipse BaSyx project (Java), driven over its HTTP API inside a container (%s)." % self.image

    def _req(self, method: str, path: str, body: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None, timeout: int = 60):
        import urllib.error
        import urllib.request
        req = urllib.request.Request(self.url + path, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers or {})

    def available(self):
        try:
            st, body, _ = self._req("GET", "/v3/api-docs", timeout=10)
        except Exception as e:  # noqa: BLE001
            return False, "no BaSyx AAS Environment answers at %s (%s); start it as described in references/tools.md" % (self.url, str(e)[:120])
        if st != 200:
            return False, "GET %s/v3/api-docs returned HTTP %d" % (self.url, st)
        try:
            paths = json.loads(body).get("paths", {})
        except ValueError:
            return False, "the server's /v3/api-docs is not JSON"
        need = ["/upload", "/serialization", "/shells", "/submodels", "/concept-descriptions"]
        miss = [p for p in need if p not in paths]
        if miss:
            return False, "the server's OpenAPI lacks %s; the procedure does not apply to this image" % ", ".join(miss)
        return True, ""

    def _log_cause(self) -> Optional[str]:
        """The exception the server logged for the last failed request (container $AAS_INTEROP_BASYX_CONTAINER, default
        aas-interop-basyx), read with docker logs; None when the logs are not reachable."""
        import re
        name = os.environ.get("AAS_INTEROP_BASYX_CONTAINER", "aas-interop-basyx")
        if not shutil.which("docker"):
            return None
        try:
            r = subprocess.run(["docker", "logs", "--tail", "600", name], capture_output=True, text=True, timeout=20)
        except Exception:  # noqa: BLE001
            return None
        hits = re.findall(r"threw exception \[Request processing failed: ([^\]]+)\]", r.stdout + r.stderr)
        return hits[-1][:300] if hits else None

    @staticmethod
    def _b64(s: str) -> str:
        import base64
        return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")

    def _ids(self, coll: str) -> List[str]:
        st, body, _ = self._req("GET", "/%s?limit=10000" % coll)
        if st != 200:
            return []
        d = json.loads(body or b"{}")
        return [x.get("id") for x in (d.get("result") or []) if isinstance(x, dict) and x.get("id")]

    def _clear(self) -> None:
        for coll in ("shells", "submodels", "concept-descriptions"):
            for i in self._ids(coll):
                self._req("DELETE", "/%s/%s" % (coll, self._b64(i)))

    def run(self, path, fmt, rev, spec_parts, workdir):
        import uuid
        self._clear()
        name = os.path.basename(path)
        boundary = "----aasinterop" + uuid.uuid4().hex
        ctype = {"aasx": "application/asset-administration-shell-package", "json": "application/json", "xml": "application/xml"}[fmt]
        body = (("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n" % (boundary, name, ctype)).encode()
                + open(path, "rb").read() + ("\r\n--%s--\r\n" % boundary).encode())
        st, resp, _ = self._req("POST", "/upload", body, {"Content-Type": "multipart/form-data; boundary=%s" % boundary}, timeout=120)
        msg = ["POST /upload -> HTTP %d %s" % (st, resp[:300].decode("utf-8", "replace"))]
        if st != 200:
            cause = self._log_cause()
            return RunResult(False, messages=msg, error="upload rejected: HTTP %d%s" % (st, " (server log: %s)" % cause if cause else " %s" % resp[:200].decode("utf-8", "replace")))
        shells, subs = self._ids("shells"), self._ids("submodels")
        if not shells and not subs:
            return RunResult(False, messages=msg, error="upload accepted (HTTP 200) but the server holds no shell and no submodel afterwards")
        q = "&".join(["aasIds=%s" % self._b64(i) for i in shells] + ["submodelIds=%s" % self._b64(i) for i in subs] + ["includeConceptDescriptions=true"])
        st, pkg, hdr = self._req("GET", "/serialization?" + q, headers={"Accept": self.PKG}, timeout=120)
        msg.append("GET /serialization (%d shells, %d submodels) -> HTTP %d, %d bytes" % (len(shells), len(subs), st, len(pkg)))
        if st != 200 or not pkg:
            return RunResult(True, messages=msg, error="serialization failed: HTTP %d %s" % (st, pkg[:200].decode("utf-8", "replace")))
        out = os.path.join(workdir, "basyx-java-%s.aasx" % os.path.splitext(name)[0])
        open(out, "wb").write(pkg)
        notes = []
        if not zipfile.is_zipfile(out):
            notes.append("the serialization response is not a ZIP package")
        self._clear()
        return RunResult(True, [(out, "aasx")], messages=msg, notes=notes)


class PackageExplorer(Tool):
    kind = "manual"
    role = "advisory"
    key = "aasx-package-explorer"
    name = "AASX Package Explorer"
    version = "not run"
    notes = "Eclipse AASX Package Explorer, the reference desktop viewer/editor (Windows, WPF)."
    manual_procedure = ("On a Windows machine with the current AASX Package Explorer release: File > Open each .aasx of the pack, note any "
                        "error dialog or log line (that is a rejection); File > Save As a new .aasx without edits; then compare each saved "
                        "package with its input through aas-interop (python -m aasinterop.run --compare-only <input> <saved>), which "
                        "classifies preserved / lossy / rejected per feature exactly as for the automated tools. JSON and XML files: "
                        "File > Import is not a round trip; use the .aasx files.")

    def available(self):
        return False, "Windows desktop application (WPF) with no headless command-line mode that runs on the audit machine (macOS); not run"

    def run(self, *a, **k):
        raise RuntimeError("manual tool")


# ------------------------------------------------------------------ planted tools (self-test only)
class PlantedLossy(Tool):
    """Self-test: aas-core 3.1 round trip that silently drops every qualifier (the defect the engine must find)."""
    kind = "roundtrip"
    role = "advisory"
    key = "planted-drop-qualifiers"
    name = "Planted tool (drops qualifiers)"
    version = "test"
    revisions = ("3.1",)
    formats = ("json", "xml")

    def not_applicable(self, rev, fmt):
        if rev != "3.1":
            return "planted tool handles 3.1 only"
        return super().not_applicable(rev, fmt)

    def run(self, path, fmt, rev, spec_parts, workdir):
        from . import canon
        J, X = canon.sdk("3.1")
        data = open(path, "rb").read()
        env = J.environment_from_jsonable(json.loads(data)) if fmt == "json" else X.from_str(data.decode("utf-8"))
        j = J.to_jsonable(env)

        def strip(n):
            if isinstance(n, dict):
                n.pop("qualifiers", None)
                for v in n.values():
                    strip(v)
            elif isinstance(n, list):
                for v in n:
                    strip(v)
        strip(j)
        out = os.path.join(workdir, "out." + ("aas.json" if fmt == "json" else "aas.xml"))
        env2 = J.environment_from_jsonable(j)
        open(out, "w", encoding="utf-8").write(json.dumps(J.to_jsonable(env2)) if fmt == "json" else X.to_str(env2))
        return RunResult(True, [(out, fmt)])


class PlantedRejecter(Tool):
    """Self-test: rejects every document containing an Entity."""
    kind = "check"
    role = "advisory"
    key = "planted-reject-entity"
    name = "Planted tool (rejects Entity)"
    version = "test"
    formats = ("json",)

    def run(self, path, fmt, rev, spec_parts, workdir):
        data = open(path, "rb").read()
        if b'"Entity"' in data:
            return RunResult(False, error="Unsupported element type Entity")
        return RunResult(True)


def _dist_version(name: str) -> str:
    import importlib.metadata as md
    import re
    want = re.sub(r"[-_.]+", "-", name).lower()
    for d in md.distributions():
        if re.sub(r"[-_.]+", "-", d.metadata["Name"] or "").lower() == want:
            return d.version
    return "not installed"


def default_tools() -> List[Tool]:
    return [AasCore("3.0"), AasCore("3.1"), Basyx(".venv-basyx1", "3.0"), Basyx(".venv", "3.1"), TestEngines(), BasyxServer(), PackageExplorer()]
