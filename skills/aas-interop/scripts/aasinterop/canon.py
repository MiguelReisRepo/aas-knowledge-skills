"""Semantic comparison of an AAS document before and after a tool, through the independent oracle (aas-core).

Both documents are read into the metamodel of their revision and turned into the canonical JSON form. Lists whose
order carries no meaning are keyed (identifiables by id, referables by idShort, language strings by language,
qualifiers by type, extensions by name, ...) so that a reordering is never reported as a loss; SubmodelElementList
children stay ordered. Every difference is classified into one feature of the test pack and one kind:

    missing     present before, absent after (data lost)
    added       absent before, present after (data invented by the tool)
    changed     present in both with a different value
    normalised  lexically different but the same value (for example 1.0 and 1 for xs:double): not a loss
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

NS_RE = re.compile(r"^https://admin-shell\.io/aas/(3/[0-2])$")

ELEMENT_FEATURE = {
    "Property": "property", "MultiLanguageProperty": "multilanguage-property", "Range": "range", "Blob": "blob", "File": "file",
    "ReferenceElement": "reference-element", "RelationshipElement": "relationship", "AnnotatedRelationshipElement": "relationship",
    "Entity": "entity", "SubmodelElementCollection": "collection", "SubmodelElementList": "list", "Operation": "operation",
    "Capability": "capability", "BasicEventElement": "basic-event",
}
CONTAINER_KEYS = {"submodelElements", "value", "statements", "annotations", "inputVariables", "outputVariables", "inoutputVariables"}
LANG_KEYS = {"description", "displayName", "preferredName", "shortName", "definition"}
NUMERIC = {"xs:double", "xs:float", "xs:decimal", "xs:integer", "xs:int", "xs:long", "xs:short", "xs:byte", "xs:unsignedInt",
           "xs:unsignedLong", "xs:unsignedShort", "xs:unsignedByte", "xs:positiveInteger", "xs:negativeInteger",
           "xs:nonNegativeInteger", "xs:nonPositiveInteger"}


def sdk(rev: str):
    if rev == "3.0":
        import aas_core3.jsonization as J
        import aas_core3.xmlization as X
        return J, X
    import aas_core3_1.jsonization as J
    import aas_core3_1.xmlization as X
    return J, X


def xml_revision(data: bytes) -> Optional[str]:
    """Revision from the root element's own namespace (default or prefixed), anchored to the full IRI."""
    m = re.search(rb"<(?:(\w+):)?environment\b([^>]*)>", data[:8192])
    if not m:
        return None
    prefix, attrs = m.group(1), m.group(2)
    want = rb"xmlns:" + prefix if prefix else rb"xmlns"
    a = re.search(re.escape(want) + rb'\s*=\s*"([^"]+)"', attrs)
    if not a:
        return None
    n = NS_RE.match(a.group(1).decode("utf-8", "replace"))
    return n.group(1).replace("/", ".") if n else None


ROOT_TAG = re.compile(rb"<(?:\w+:)?environment\b[^>]*>")
SCHEMA_LOC = re.compile(rb'\s+(\w+):(?:schemaLocation|noNamespaceSchemaLocation)\s*=\s*"[^"]*"')


def strip_schema_location(data: bytes) -> bytes:
    """Remove xsi:schemaLocation / xsi:noNamespaceSchemaLocation from the root start tag before the aas-core reader
    sees it. They are XML Schema instance hints (the xsi namespace), not AAS content, and the AAS XSD validates a
    document carrying them; aas-core's XML reader rejects any attribute on the root ("Expected no attributes"), which
    would wrongly turn a writer that adds the hint into "invalid-output". The same as $schema/$id for JSON."""
    m = ROOT_TAG.search(data[:8192])
    if not m:
        return data
    tag = m.group(0)
    xsi = [p for p, ns in re.findall(rb'xmlns:(\w+)\s*=\s*"([^"]+)"', tag) if ns == b"http://www.w3.org/2001/XMLSchema-instance"]
    new = SCHEMA_LOC.sub(lambda a: b"" if a.group(1) in xsi else a.group(0), tag)
    return data if new == tag else data[:m.start()] + new + data[m.end():]


def read(data: bytes, kind: str, rev_hint: Optional[str]) -> Tuple[Optional[dict], Optional[str], Optional[str]]:
    """(canonical jsonable, revision used, error). XML: the anchored root namespace decides the revision.
    JSON: the hint first, then the other 3.x SDK (JSON carries no namespace)."""
    if kind == "xml":
        rev = xml_revision(data)
        if rev not in ("3.0", "3.1"):
            return None, rev, "XML root namespace is not an AAS 3.0/3.1 namespace (detected: %s)" % (rev or "none")
        J, X = sdk(rev)
        try:
            return J.to_jsonable(X.from_str(strip_schema_location(data).decode("utf-8-sig"))), rev, None
        except Exception as e:  # noqa: BLE001
            return None, rev, "aas-core %s cannot read the XML: %s" % (rev, str(e)[:300])
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except Exception as e:  # noqa: BLE001
        return None, None, "not well-formed JSON: %s" % str(e)[:200]
    if isinstance(raw, dict):
        raw = {k: v for k, v in raw.items() if k not in ("$schema", "$id")}
    errs = []
    for rev in [r for r in (rev_hint, "3.1", "3.0") if r][:3]:
        J, X = sdk(rev)
        try:
            return J.to_jsonable(J.environment_from_jsonable(raw)), rev, None
        except Exception as e:  # noqa: BLE001
            errs.append("aas-core %s: %s" % (rev, str(e)[:240]))
    return None, None, "; ".join(dict.fromkeys(errs))


# ------------------------------------------------------------------ keyed canonical form
class KeyedMap(dict):
    """A list whose order carries no meaning, keyed by identity (built by `keyed`)."""


def _ref_key(r: Any) -> str:
    try:
        return "/".join("%s:%s" % (k.get("type"), k.get("value")) for k in r.get("keys", []))
    except AttributeError:
        return json.dumps(r, sort_keys=True)


def _keyed(items: List[Any], keyf) -> "KeyedMap":
    out = KeyedMap()
    for i, it in enumerate(items):
        try:
            k = keyf(it)
        except Exception:  # noqa: BLE001
            k = None
        k = str(k) if k not in (None, "") else "#%d" % i
        while k in out:
            k += "'"
        out[k] = it
    return out


def keyed(node: Any, parent_key: str = "", parent_type: str = "") -> Any:
    if isinstance(node, dict):
        mt = node.get("modelType", parent_type)
        return {k: keyed(v, k, mt) for k, v in node.items()}
    if not isinstance(node, list):
        return node
    k = parent_key
    if k in ("assetAdministrationShells", "submodels", "conceptDescriptions") and all(isinstance(x, dict) and "id" in x for x in node):
        d = _keyed(node, lambda x: x["id"])
    elif k in ("submodels", "isCaseOf", "supplementalSemanticIds", "refersTo"):
        d = _keyed(node, _ref_key)
    elif k in LANG_KEYS or (k == "value" and parent_type == "MultiLanguageProperty"):
        d = _keyed(node, lambda x: x["language"])
    elif k == "qualifiers":
        d = _keyed(node, lambda x: x["type"])
    elif k in ("extensions", "specificAssetIds"):
        d = _keyed(node, lambda x: x["name"])
    elif k == "embeddedDataSpecifications":
        d = _keyed(node, lambda x: _ref_key(x["dataSpecification"]))
    elif k == "valueReferencePairs":
        d = _keyed(node, lambda x: x["value"])
    elif k in ("inputVariables", "outputVariables", "inoutputVariables"):
        d = _keyed(node, lambda x: x["value"]["idShort"])
    elif k in CONTAINER_KEYS and parent_type != "SubmodelElementList" and all(isinstance(x, dict) and "modelType" in x for x in node):
        d = _keyed(node, lambda x: x.get("idShort"))
    else:
        return [keyed(x, k, parent_type) for x in node]  # ordered: SubmodelElementList children, reference keys
    return KeyedMap((kk, keyed(v, k, parent_type)) for kk, v in d.items())


# ------------------------------------------------------------------ diff with feature attribution
def _num(v: str):
    try:
        return Decimal(v.strip())
    except (InvalidOperation, AttributeError):
        return None


def same_value(a: Any, b: Any, value_type: Optional[str]) -> bool:
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    if value_type in NUMERIC:
        x, y = _num(a), _num(b)
        return x is not None and y is not None and x == y
    if value_type == "xs:boolean":
        m = {"true": True, "1": True, "false": False, "0": False}
        return a.strip() in m and b.strip() in m and m[a.strip()] == m[b.strip()]
    if value_type == "xs:dateTime":
        try:
            p = lambda s: _dt.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))  # noqa: E731
            return p(a) == p(b)
        except ValueError:
            return False
    return False


# Attributes with a metamodel default: writing the default explicitly, or omitting it, does not change the document.
DEFAULTS = {("Submodel", "kind"): "Instance", ("SubmodelElementList", "orderRelevant"): True}
DATETIME_KEYS = {"lastUpdate"}

META = ("embeddedDataSpecifications", "extensions", "qualifiers", "description", "displayName")
TOP_LABEL = {"assetAdministrationShells": "Shells", "submodels": "Submodels", "conceptDescriptions": "ConceptDescriptions"}
ID_LABEL = {"AssetAdministrationShell": "Shell", "Submodel": "Submodel", "ConceptDescription": "ConceptDescription"}


_NO = object()


def _empty(v: Any) -> bool:
    """An empty object or list carries no information (for example an empty administration written by a tool)."""
    return isinstance(v, (dict, list)) and len(v) == 0


class St:
    __slots__ = ("top", "shell_pos", "elems", "label", "key", "vt", "meta")

    def __init__(self, top="", shell_pos=0, elems=(), label="", key="", vt=None, meta=()):
        self.top, self.shell_pos, self.elems, self.label, self.key, self.vt, self.meta = top, shell_pos, elems, label, key, vt, meta

    def copy(self, **kw) -> "St":
        n = St(self.top, self.shell_pos, self.elems, self.label, self.key, self.vt, self.meta)
        for k, v in kw.items():
            setattr(n, k, v)
        return n


def feature_of(st: St, whole_element: bool) -> str:
    if "embeddedDataSpecifications" in st.meta:
        return "eds-iec61360"
    if "extensions" in st.meta:
        return "extensions"
    if "qualifiers" in st.meta:
        return "qualifiers"
    if st.top == "conceptDescriptions":
        return "concept-descriptions"
    if "description" in st.meta or "displayName" in st.meta:
        return "lang-strings"
    if st.elems:
        if whole_element and len(st.elems) >= 2:
            return ELEMENT_FEATURE.get(st.elems[-2], "property")
        return ELEMENT_FEATURE.get(st.elems[-1], "property")
    if st.top == "submodels":
        return "submodel-metadata"
    if st.top == "assetAdministrationShells":
        return "multiple-shells" if st.shell_pos > 0 else "shell-identity"
    return "shell-identity"


def short(v: Any) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= 120 else s[:117] + "..."


def _child_of_map(st: St, k: str, node: Any, pos: int) -> St:
    """State for an entry of a keyed map (an element, an identifiable, a language string, a qualifier, ...)."""
    if isinstance(node, dict) and node.get("modelType") in ELEMENT_FEATURE:
        vt = node.get("valueType") if isinstance(node.get("valueType"), str) else None
        return st.copy(elems=st.elems + (node["modelType"],), label="%s > %s" % (st.label, node.get("idShort") or k), vt=vt, key="")
    if isinstance(node, dict) and node.get("modelType") in ID_LABEL:
        return st.copy(label="%s %s" % (ID_LABEL[node["modelType"]], node.get("idShort") or node.get("id")), key="",
                       shell_pos=pos if st.top == "assetAdministrationShells" else st.shell_pos)
    if isinstance(node, dict) and isinstance(node.get("value"), dict) and node["value"].get("modelType") in ELEMENT_FEATURE:  # operation variable
        el = node["value"]
        return st.copy(label="%s.%s" % (st.label, st.key), key="")
    vt = node.get("valueType") if isinstance(node, dict) and isinstance(node.get("valueType"), str) else st.vt
    return st.copy(label="%s[%s]" % (st.label, k), key="", vt=vt)


def diff(before: dict, after: dict) -> List[dict]:
    """Differences between two aas-core jsonables of the same environment."""
    out: List[dict] = []

    def is_el(n):
        return isinstance(n, dict) and n.get("modelType") in ELEMENT_FEATURE

    def rec(x: Any, y: Any, st: St):
        if isinstance(x, KeyedMap) and isinstance(y, KeyedMap):
            keys = list(x) + [k for k in y if k not in x]
            for pos, k in enumerate(keys):
                c = _child_of_map(st, k, x.get(k, y.get(k)), pos)
                if k not in y:
                    out.append(entry(c, "missing", x[k], None, is_el(x[k])))
                elif k not in x:
                    out.append(entry(c, "added", None, y[k], is_el(y[k])))
                else:
                    rec(x[k], y[k], c)
            return
        if isinstance(x, dict) and isinstance(y, dict) and not isinstance(x, KeyedMap) and not isinstance(y, KeyedMap):
            keys = list(x) + [k for k in y if k not in x]
            for k in keys:
                if not st.top:
                    c = st.copy(top=k, label=TOP_LABEL.get(k, k), key=k)
                else:
                    v = x.get(k, y.get(k))
                    lab = st.label if (k in ("submodelElements", "value") and isinstance(v, (list, KeyedMap))) else "%s.%s" % (st.label, k)
                    c = st.copy(key=k, label=lab, meta=st.meta + ((k,) if k in META else ()))
                    if k in ("qualifiers", "extensions"):
                        c.vt = None
                dflt = DEFAULTS.get((x.get("modelType") or y.get("modelType"), k), _NO)
                if not (x.get("modelType") or y.get("modelType")):
                    if k == "kind" and st.meta and st.meta[-1] == "qualifiers":
                        dflt = "ConceptQualifier"  # aas-core-meta: Qualifier.kind, Default Concept_qualifier
                    elif k == "valueType" and st.meta and st.meta[-1] == "extensions":
                        dflt = "xs:string"  # aas-core-meta: Extension.value_type, Default String
                if k not in y:
                    out.append(entry(c, "normalised" if (x[k] == dflt or _empty(x[k])) else "missing", x[k], None, False))
                elif k not in x:
                    out.append(entry(c, "normalised" if (y[k] == dflt or _empty(y[k])) else "added", None, y[k], False))
                else:
                    rec(x[k], y[k], c)
            return
        if isinstance(x, list) and isinstance(y, list):
            if x != y and len(x) == len(y) and x and all(is_el(n) for n in x + y):
                dx = [json.dumps(n, sort_keys=True) for n in x]
                dy = [json.dumps(n, sort_keys=True) for n in y]
                if sorted(dx) == sorted(dy):  # same items, different order: one difference on the list itself
                    out.append(entry(st, "changed", "item order %s" % [dx.index(v) for v in dx], "item order %s" % [dx.index(v) for v in dy], False))
                    return
            for i in range(max(len(x), len(y))):
                node = x[i] if i < len(x) else y[i]
                if is_el(node):
                    vt = node.get("valueType") if isinstance(node.get("valueType"), str) else None
                    c = st.copy(elems=st.elems + (node["modelType"],), label="%s > [%d]" % (st.label, i), vt=vt, key="")
                else:
                    c = st.copy(label="%s[%d]" % (st.label, i))
                if i >= len(y):
                    out.append(entry(c, "missing", x[i], None, is_el(x[i])))
                elif i >= len(x):
                    out.append(entry(c, "added", None, y[i], is_el(y[i])))
                else:
                    rec(x[i], y[i], c)
            return
        if x != y:
            eq = (st.key in ("value", "min", "max") and same_value(x, y, st.vt)) or (st.key in DATETIME_KEYS and same_value(x, y, "xs:dateTime"))
            kind = "normalised" if eq else "changed"
            out.append(entry(st, kind, x, y, False))

    rec(keyed(before), keyed(after), St())
    return out


def entry(st: St, kind: str, before: Any, after: Any, whole_element: bool) -> dict:
    return {"feature": feature_of(st, whole_element), "kind": kind, "path": st.label.strip(),
            "before": short(before) if before is not None else None, "after": short(after) if after is not None else None}


def file_elements(j: dict) -> List[Tuple[str, str]]:
    """(readable path, value) of every File element in a canonical jsonable."""
    out: List[Tuple[str, str]] = []

    def walk(els, label):
        for el in els or []:
            if not isinstance(el, dict):
                continue
            lab = "%s > %s" % (label, el.get("idShort") or "?")
            if el.get("modelType") == "File" and isinstance(el.get("value"), str):
                out.append((lab, el["value"]))
            for k in ("value", "statements", "annotations"):
                if isinstance(el.get(k), list):
                    walk(el[k], lab)
    for sm in j.get("submodels", []) or []:
        walk(sm.get("submodelElements"), "Submodel %s" % sm.get("idShort", sm.get("id")))
    return out
