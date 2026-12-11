"""Minimal, read-only AASX (IDTA-01005 Part 5) reader: follows _rels/.rels -> aasx-origin -> aas-spec, collects the
aas-suppl targets of each spec part and the OPC thumbnail. Nothing is extracted to disk; entry sizes are bounded."""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
from typing import Dict, List, Optional

MAX_ENTRY = 256 * 1024 * 1024
REL_RE = re.compile(r"<Relationship\b([^>]*)/?>", re.S)
ATTR_RE = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
ORIGIN = ("http://admin-shell.io/aasx/relationships/aasx-origin", "http://www.admin-shell.io/aasx/relationships/aasx-origin")
SPEC = ("http://admin-shell.io/aasx/relationships/aas-spec", "http://www.admin-shell.io/aasx/relationships/aas-spec")
SUPPL = ("http://admin-shell.io/aasx/relationships/aas-suppl", "http://www.admin-shell.io/aasx/relationships/aas-suppl")
THUMB = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"


class Package:
    def __init__(self, data: bytes):
        self.error: Optional[str] = None
        self.entries: Dict[str, zipfile.ZipInfo] = {}
        self.spec_parts: List[str] = []          # part names without leading slash
        self.suppl: Dict[str, List[str]] = {}    # spec part -> supplementary part names
        self.thumbnail: Optional[str] = None
        self.external: List[str] = []           # AASX relationship types found with TargetMode="External" (skipped)
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
            for i in self.zip.infolist():
                self.entries.setdefault(i.filename, i)
        except zipfile.BadZipFile as e:
            self.zip = None
            self.error = "not a ZIP archive: %s" % e
            return
        root = self.rels("_rels/.rels", "")
        for t, target in root:
            if t == THUMB:
                self.thumbnail = target
        for origin in [tg for t, tg in root if t in ORIGIN]:
            for t, target in self.rels(rels_name(origin), origin):
                if t in SPEC:
                    self.spec_parts.append(target)
                    self.suppl[target] = [tg for tt, tg in self.rels(rels_name(target), target) if tt in SUPPL]
        if not self.spec_parts:
            self.error = "no aas-spec part reachable through _rels/.rels -> aasx-origin"
            if self.external:
                self.error += ("; the package declares %s with TargetMode=\"External\" (an OPC relationship to a resource outside the "
                               "package), so the part inside the ZIP is not a package part reached by it" % ", ".join(sorted(set(self.external))))

    def read(self, name: str) -> Optional[bytes]:
        info = self.entries.get(name.lstrip("/"))
        if info is None or info.file_size > MAX_ENTRY or self.zip is None:
            return None
        return self.zip.read(info)

    def rels(self, rels_part: str, source: str):
        raw = self.read(rels_part)
        if raw is None:
            return []
        out = []
        base = posixpath.dirname(source.lstrip("/"))
        for m in REL_RE.finditer(raw.decode("utf-8", "replace")):
            a = dict(ATTR_RE.findall(m.group(1)))
            if a.get("TargetMode") == "External" or "Target" not in a:
                if a.get("TargetMode") == "External" and a.get("Type", "").rsplit("/", 1)[-1] in ("aasx-origin", "aas-spec", "aas-suppl"):
                    self.external.append(a["Type"].rsplit("/", 1)[-1])
                continue
            tg = a["Target"]
            name = tg.lstrip("/") if tg.startswith("/") else posixpath.normpath(posixpath.join(base, tg))
            out.append((a.get("Type", ""), name))
        return out


def rels_name(part: str) -> str:
    part = part.lstrip("/")
    d, b = posixpath.split(part)
    return posixpath.join(d, "_rels", b + ".rels")


def kind_of(name: str) -> str:
    return "json" if name.lower().endswith(".json") else "xml"
