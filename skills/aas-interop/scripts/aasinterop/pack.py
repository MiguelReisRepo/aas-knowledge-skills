"""The interop test pack: small AAS documents, one per tricky feature, in AAS 3.0 and 3.1, each as .aas.json,
.aas.xml and .aasx. Every document is generated from a JSON model through the aas-core SDK of its revision and
verified with it, so the only thing a document exercises is its feature. Output is byte-deterministic (fixed ZIP
timestamps, sorted entries), so a regenerated pack can be compared with the committed one.

    python -m aasinterop.pack --out <dir>      (default: the skill's pack/ folder)
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import os
import sys
import zipfile
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
DEFAULT_OUT = os.path.join(SKILL, "pack")

REVISIONS = ("3.0", "3.1")
FORMATS = ("json", "xml", "aasx")
FIXED = (2026, 1, 1, 0, 0, 0)

# Tiny but well-formed binary payloads (a PDF and a 1x1 PNG) for supplementary files and thumbnails.
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
SUPPL_PATH = "/aasx/files/datasheet.pdf"
THUMB_PATH = "/aasx/thumbnail.png"

# feature key -> (title, what the document exercises)
FEATURES: Dict[str, Tuple[str, str]] = {
    "baseline": ("Baseline document", "One shell, one submodel, one string Property: tells whether a tool reads this revision and format at all"),
    "shell-identity": ("Shell and asset identity", "Single shell with displayName/description, administration (version, revision, templateId), assetInformation with assetType, specificAssetIds with externalSubjectId, derivedFrom (to a shell outside the file), defaultThumbnail"),
    "submodel-metadata": ("Submodel metadata", "Submodel kind Template, semanticId with supplementalSemanticIds, administration, category, submodel-level description"),
    "lang-strings": ("Multi-language texts", "description and displayName in four languages on elements, a language tag with region (de-CH)"),
    "property": ("Property value types", "Property with xs:string, xs:int, xs:boolean, xs:double, xs:decimal, xs:dateTime, xs:date, xs:anyURI, xs:long; valueId; semanticId with supplementalSemanticIds (the ECLASS pairing IDTA templates use); empty value"),
    "multilanguage-property": ("MultiLanguageProperty", "MLP with en, de, fr, pt, zh-Hans values and a valueId"),
    "range": ("Range", "Range with min and max, and a Range with min only"),
    "blob": ("Blob", "Blob with contentType and base64 value"),
    "file": ("File and supplementary file", "File pointing to a supplementary part in the package, and a File with an external https URL"),
    "reference-element": ("ReferenceElement and ModelReference chains", "ModelReference Submodel > SubmodelElementCollection > Property, ModelReference to a ConceptDescription, ExternalReference with referredSemanticId"),
    "relationship": ("Relationship elements", "RelationshipElement and AnnotatedRelationshipElement with annotations"),
    "entity": ("Entity statements", "SelfManagedEntity with globalAssetId and statements holding a nested CoManagedEntity with its own statements; a SelfManagedEntity identified by specificAssetIds only"),
    "collection": ("Nested SubmodelElementCollections", "SubmodelElementCollection three levels deep, and an empty one"),
    "list": ("SubmodelElementLists", "SML of Property (orderRelevant, valueTypeListElement, semanticIdListElement), SML of SMC, SML of SML, empty SML"),
    "operation": ("Operation", "Operation with input, output and inoutput variables"),
    "capability": ("Capability", "Capability element with semanticId"),
    "basic-event": ("BasicEventElement", "BasicEventElement with observed, direction, state, messageTopic, messageBroker, lastUpdate, minInterval, maxInterval"),
    "qualifiers": ("Qualifiers", "Qualifiers of kind ConceptQualifier, ValueQualifier, TemplateQualifier with valueType, value, valueId and semanticId, on a submodel and on elements"),
    "extensions": ("Extensions", "Extensions with name, valueType, value, semanticId and refersTo on a shell, a submodel and an element"),
    "eds-iec61360": ("Embedded data specifications (IEC 61360)", "IEC 61360 content with preferredName, shortName, unit, unitId, sourceOfDefinition, symbol, dataType, definition, valueFormat, valueList, levelType, value; on a ConceptDescription and on an element"),
    "concept-descriptions": ("ConceptDescriptions", "Several ConceptDescriptions with isCaseOf, category, displayName, administration"),
    "multiple-shells": ("Multiple shells", "Two shells and three submodels in one environment, with shell-to-submodel references"),
    "package-json-spec": ("AASX with a JSON spec part", "Package whose only aas-spec part is AAS JSON (Part 5 allows XML or JSON), with a supplementary file"),
    "package-dual-spec": ("AASX with XML and JSON spec parts", "Package holding the same environment as XML and as JSON, each with its aas-suppl relationship"),
    "package-www-relationships": ("AASX with deprecated relationship IRIs", "Package using the http://www.admin-shell.io/aasx/relationships/ IRIs, deprecated by Part 5 v3.1 but found in packages written by older tools"),
}

# Package-level features exist only as .aasx; their environment is the File document.
PACKAGE_FEATURES = {"package-json-spec": {"spec": ("json",)}, "package-dual-spec": {"spec": ("xml", "json")},
                    "package-www-relationships": {"spec": ("xml",), "www": True}}

ORDER = list(FEATURES)


# ------------------------------------------------------------------ helpers
def ext(v: str, referred: Optional[str] = None) -> dict:
    r = {"type": "ExternalReference", "keys": [{"type": "GlobalReference", "value": v}]}
    if referred:
        r["referredSemanticId"] = ext(referred)
    return r


def mref(*keys: Tuple[str, str]) -> dict:
    return {"type": "ModelReference", "keys": [{"type": t, "value": v} for t, v in keys]}


def ls(*pairs: Tuple[str, str]) -> List[dict]:
    return [{"language": l, "text": t} for l, t in pairs]


def iec_iri(rev: str) -> str:
    return "https://admin-shell.io/DataSpecificationTemplates/DataSpecificationIec61360/3" + ("/0" if rev == "3.0" else "")


def iec(rev: str, full: bool = False) -> List[dict]:
    c = {"modelType": "DataSpecificationIec61360", "preferredName": ls(("en", "Rated voltage"), ("de", "Nennspannung")),
         "definition": ls(("en", "Voltage the device is designed for."), ("de", "Spannung, fuer die das Geraet ausgelegt ist.")),
         "dataType": "REAL_MEASURE", "unit": "V"}
    if full:
        c.update({
            "shortName": ls(("en", "U_rated"), ("de", "U_nenn")),
            "unitId": ext("https://example.com/units/volt"),
            "sourceOfDefinition": "Example dictionary 2026",
            "symbol": "U",
            "valueFormat": "NR2..3.1",
            "valueList": {"valueReferencePairs": [
                {"value": "230", "valueId": ext("https://example.com/values/230V")},
                {"value": "400", "valueId": ext("https://example.com/values/400V")},
            ]},
            "levelType": {"min": False, "nom": True, "typ": False, "max": True},
        })
    return [{"dataSpecification": ext(iec_iri(rev)), "dataSpecificationContent": c}]


SHELL_ID = "https://example.com/ids/aas/interop-0001"
ASSET_ID = "https://example.com/ids/asset/interop-0001"
SM_ID = "https://example.com/ids/sm/interop-0001"


def env(elements: List[dict], *, shell_extra: Optional[dict] = None, sm_extra: Optional[dict] = None,
        cds: Optional[List[dict]] = None, extra_sms: Optional[List[dict]] = None, extra_shells: Optional[List[dict]] = None) -> dict:
    shell = {"modelType": "AssetAdministrationShell", "id": SHELL_ID, "idShort": "InteropShell",
             "assetInformation": {"assetKind": "Instance", "globalAssetId": ASSET_ID},
             "submodels": [mref(("Submodel", SM_ID))] + [mref(("Submodel", s["id"])) for s in (extra_sms or []) if not s.get("_detached")]}
    for k, v in (shell_extra or {}).items():
        if k == "assetInformation":
            shell["assetInformation"].update(v)
        else:
            shell[k] = v
    sm = {"modelType": "Submodel", "id": SM_ID, "idShort": "InteropSubmodel", "kind": "Instance",
          "semanticId": ext("https://example.com/sm/InteropSubmodel/1/0"), "submodelElements": elements}
    sm.update(sm_extra or {})
    sms = [sm] + [{k: v for k, v in s.items() if k != "_detached"} for s in (extra_sms or [])]
    e = {"assetAdministrationShells": [shell] + (extra_shells or []), "submodels": sms}
    if cds:
        e["conceptDescriptions"] = cds
    return e


def prop(id_short: str, vt: str, value: Optional[str] = "x", **kw) -> dict:
    p = {"modelType": "Property", "idShort": id_short, "valueType": vt}
    if value is not None:
        p["value"] = value
    p.update(kw)
    return p


# ------------------------------------------------------------------ the documents (JSON models, revision-aware)
def model_for(feature: str, rev: str) -> Tuple[dict, List[Tuple[str, bytes]], Optional[bytes]]:
    """(environment JSON, supplementary files [(part path, bytes)], thumbnail bytes or None)."""
    suppl: List[Tuple[str, bytes]] = []
    thumb = None
    if feature in PACKAGE_FEATURES:
        return model_for("file", rev)
    if feature == "baseline":
        return env([prop("SerialNumber", "xs:string", "SN-0001")]), suppl, thumb
    if feature == "shell-identity":
        thumb = PNG
        derived = "https://example.com/ids/aas/interop-type-0001"
        e = env([prop("SerialNumber", "xs:string", "SN-0001")], shell_extra={
            "displayName": ls(("en", "Interop shell"), ("de", "Interop-Verwaltungsschale")),
            "description": ls(("en", "Shell used by the interoperability test pack."), ("de", "Verwaltungsschale des Interop-Testpakets.")),
            "administration": {"version": "2", "revision": "1", "templateId": "https://example.com/templates/shell/2/1"},
            "derivedFrom": mref(("AssetAdministrationShell", derived)),
            "assetInformation": {"assetType": "https://example.com/ids/assettype/drive",
                                 "specificAssetIds": [
                                     {"name": "serialNumber", "value": "SN-0001", "externalSubjectId": ext("https://example.com/ids/manufacturer")},
                                     {"name": "manufacturerPartId", "value": "MPN-42"}],
                                 "defaultThumbnail": {"path": THUMB_PATH, "contentType": "image/png"}},
        })
        return e, suppl, thumb
    if feature == "submodel-metadata":
        return env([prop("SerialNumber", "xs:string", "SN-0001")], sm_extra={
            "kind": "Template", "category": "PARAMETER",
            "description": ls(("en", "Submodel used as a template."), ("fr", "Sous-modele utilise comme modele.")),
            "supplementalSemanticIds": [ext("urn:example:supplemental:1"), ext("urn:example:supplemental:2")],
            "administration": {"version": "1", "revision": "3", "templateId": "https://example.com/templates/sm/1/3"},
        }), suppl, thumb
    if feature == "lang-strings":
        return env([prop("Colour", "xs:string", "red",
                         displayName=ls(("en", "Colour"), ("de", "Farbe"), ("fr", "Couleur"), ("de-CH", "Farbe (CH)")),
                         description=ls(("en", "Housing colour."), ("de", "Gehaeusefarbe."), ("fr", "Couleur du boitier."), ("pt", "Cor da caixa.")))]), suppl, thumb
    if feature == "property":
        return env([
            prop("Text", "xs:string", "hello", valueId=ext("https://example.com/values/hello"), semanticId=ext("https://example.com/cd/Text"),
                 supplementalSemanticIds=[ext("0173-1#02-AAO677#002"), ext("urn:example:supplemental:text")]),
            prop("Count", "xs:int", "42"),
            prop("Flag", "xs:boolean", "true"),
            prop("Ratio", "xs:double", "0.125"),
            prop("Price", "xs:decimal", "19.99"),
            prop("Stamp", "xs:dateTime", "2026-01-01T12:00:00Z"),
            prop("Day", "xs:date", "2026-01-01"),
            prop("Link", "xs:anyURI", "https://example.com/doc"),
            prop("Big", "xs:long", "9007199254740993"),
            prop("NoValue", "xs:string", None),
        ]), suppl, thumb
    if feature == "multilanguage-property":
        return env([{"modelType": "MultiLanguageProperty", "idShort": "ProductName",
                     "value": ls(("en", "Drive unit"), ("de", "Antriebseinheit"), ("fr", "Unite d'entrainement"), ("pt", "Unidade de acionamento"), ("zh-Hans", "驱动单元")),
                     "valueId": ext("https://example.com/values/drive-unit")}]), suppl, thumb
    if feature == "range":
        return env([{"modelType": "Range", "idShort": "TemperatureRange", "valueType": "xs:double", "min": "-20.5", "max": "60"},
                    {"modelType": "Range", "idShort": "MinOnly", "valueType": "xs:int", "min": "5"}]), suppl, thumb
    if feature == "blob":
        return env([{"modelType": "Blob", "idShort": "Config", "contentType": "application/json", "value": "eyJrZXkiOiAidmFsdWUifQ=="}]), suppl, thumb
    if feature == "file":
        suppl.append((SUPPL_PATH, PDF))
        return env([{"modelType": "File", "idShort": "Datasheet", "contentType": "application/pdf", "value": SUPPL_PATH},
                    {"modelType": "File", "idShort": "Manual", "contentType": "application/pdf", "value": "https://example.com/manual.pdf"}]), suppl, thumb
    if feature == "reference-element":
        cd_id = "https://example.com/cd/RatedVoltage"
        return env([
            {"modelType": "SubmodelElementCollection", "idShort": "Ratings", "value": [prop("RatedVoltage", "xs:double", "230")]},
            {"modelType": "ReferenceElement", "idShort": "ToProperty", "value": mref(("Submodel", SM_ID), ("SubmodelElementCollection", "Ratings"), ("Property", "RatedVoltage"))},
            {"modelType": "ReferenceElement", "idShort": "ToConcept", "value": mref(("ConceptDescription", cd_id))},
            {"modelType": "ReferenceElement", "idShort": "ToExternal", "value": ext("https://example.com/external/doc", referred="https://example.com/cd/Document")},
            {"modelType": "ReferenceElement", "idShort": "Unset"},
        ], cds=[{"modelType": "ConceptDescription", "id": cd_id, "idShort": "RatedVoltage"}]), suppl, thumb
    if feature == "relationship":
        a = mref(("Submodel", SM_ID), ("Property", "Motor"))
        b = mref(("Submodel", SM_ID), ("Property", "Gearbox"))
        return env([prop("Motor", "xs:string", "M1"), prop("Gearbox", "xs:string", "G1"),
                    {"modelType": "RelationshipElement", "idShort": "DrivesGearbox", "first": a, "second": b},
                    {"modelType": "AnnotatedRelationshipElement", "idShort": "Coupled", "first": a, "second": b,
                     "annotations": [prop("Torque", "xs:double", "12.5"), {"modelType": "MultiLanguageProperty", "idShort": "Note", "value": ls(("en", "flexible coupling"))}]}]), suppl, thumb
    if feature == "entity":
        return env([{"modelType": "Entity", "idShort": "Machine", "entityType": "SelfManagedEntity", "globalAssetId": "https://example.com/ids/asset/machine",
                     "statements": [prop("Weight", "xs:double", "120"),
                                    {"modelType": "Entity", "idShort": "Motor", "entityType": "CoManagedEntity",
                                     "statements": [prop("Power", "xs:double", "1.5"),
                                                    {"modelType": "Entity", "idShort": "Sensor", "entityType": "CoManagedEntity"}]}]},
                    {"modelType": "Entity", "idShort": "Pump", "entityType": "SelfManagedEntity",
                     "specificAssetIds": [{"name": "serialNumber", "value": "PX-7"}]}]), suppl, thumb
    if feature == "collection":
        return env([{"modelType": "SubmodelElementCollection", "idShort": "Level1", "value": [
            prop("ItemA", "xs:string", "1"),
            {"modelType": "SubmodelElementCollection", "idShort": "Level2", "value": [
                prop("ItemB", "xs:string", "2"),
                {"modelType": "SubmodelElementCollection", "idShort": "Level3", "value": [prop("ItemC", "xs:string", "3")]}]}]},
            {"modelType": "SubmodelElementCollection", "idShort": "Empty"}]), suppl, thumb
    if feature == "list":
        sem = "https://example.com/cd/Measurement"
        return env([
            {"modelType": "SubmodelElementList", "idShort": "Measurements", "orderRelevant": True, "semanticIdListElement": ext(sem),
             "typeValueListElement": "Property", "valueTypeListElement": "xs:double",
             "value": [{"modelType": "Property", "valueType": "xs:double", "value": v, "semanticId": ext(sem)} for v in ("3.5", "1.25", "2")]},
            {"modelType": "SubmodelElementList", "idShort": "Addresses", "orderRelevant": False, "typeValueListElement": "SubmodelElementCollection",
             "value": [{"modelType": "SubmodelElementCollection", "value": [prop("Street", "xs:string", s)]} for s in ("Main St 1", "Side St 2")]},
            {"modelType": "SubmodelElementList", "idShort": "Matrix", "typeValueListElement": "SubmodelElementList",
             "value": [{"modelType": "SubmodelElementList", "typeValueListElement": "Property", "valueTypeListElement": "xs:int",
                        "value": [{"modelType": "Property", "valueType": "xs:int", "value": str(i)} for i in r]} for r in ((1, 2), (3, 4))]},
            {"modelType": "SubmodelElementList", "idShort": "EmptyList", "typeValueListElement": "Property", "valueTypeListElement": "xs:string"},
        ]), suppl, thumb
    if feature == "operation":
        ov = lambda p: {"value": p}  # noqa: E731
        return env([{"modelType": "Operation", "idShort": "Calibrate",
                     "inputVariables": [ov(prop("Offset", "xs:double", "0.1")), ov(prop("Mode", "xs:string", "fast"))],
                     "outputVariables": [ov(prop("Result", "xs:boolean", "true"))],
                     "inoutputVariables": [ov(prop("Counter", "xs:int", "7"))]}]), suppl, thumb
    if feature == "capability":
        return env([{"modelType": "Capability", "idShort": "Drilling", "semanticId": ext("https://example.com/capabilities/drilling")}]), suppl, thumb
    if feature == "basic-event":
        return env([prop("Temperature", "xs:double", "21.5"),
                    {"modelType": "BasicEventElement", "idShort": "TemperatureChanged", "observed": mref(("Submodel", SM_ID), ("Property", "Temperature")),
                     "direction": "output", "state": "on", "messageTopic": "plant/line1/temp",
                     "messageBroker": mref(("Submodel", SM_ID), ("Property", "Temperature")),
                     "lastUpdate": "2026-01-01T12:00:00Z", "minInterval": "PT1S", "maxInterval": "PT1M"}]), suppl, thumb
    if feature == "qualifiers":
        q = lambda kind, t, vt, v, **kw: dict({"kind": kind, "type": t, "valueType": vt, "value": v}, **kw)  # noqa: E731
        return env([prop("Voltage", "xs:double", "230", qualifiers=[
                        q("ConceptQualifier", "ExampleQualifier", "xs:string", "A", semanticId=ext("https://example.com/qualifiers/example")),
                        q("ValueQualifier", "ExpressionSemantic", "xs:string", "Measurement", valueId=ext("https://example.com/values/measurement")),
                        q("TemplateQualifier", "SMT/Cardinality", "xs:string", "One")])],
                   sm_extra={"kind": "Template", "qualifiers": [q("TemplateQualifier", "SMT/Version", "xs:string", "1.0")]}), suppl, thumb
    if feature == "extensions":
        x = lambda n, v, **kw: dict({"name": n, "valueType": "xs:string", "value": v}, **kw)  # noqa: E731
        return env([prop("Voltage", "xs:double", "230", extensions=[x("vendor:origin", "measured", semanticId=ext("https://example.com/ext/origin"),
                                                                    refersTo=[mref(("Submodel", SM_ID))])])],
                   shell_extra={"extensions": [x("vendor:workflow", "approved")]},
                   sm_extra={"extensions": [x("vendor:revisionNote", "imported from ERP")]}), suppl, thumb
    if feature == "eds-iec61360":
        cd_id = "https://example.com/cd/RatedVoltage"
        return env([prop("RatedVoltage", "xs:double", "230", semanticId=ext(cd_id), embeddedDataSpecifications=iec(rev))],
                   cds=[{"modelType": "ConceptDescription", "id": cd_id, "idShort": "RatedVoltage", "embeddedDataSpecifications": iec(rev, full=True)}]), suppl, thumb
    if feature == "concept-descriptions":
        return env([prop("RatedVoltage", "xs:double", "230", semanticId=ext("https://example.com/cd/RatedVoltage"))], cds=[
            {"modelType": "ConceptDescription", "id": "https://example.com/cd/RatedVoltage", "idShort": "RatedVoltage", "category": "PROPERTY",
             "displayName": ls(("en", "Rated voltage"), ("de", "Nennspannung")), "administration": {"version": "1", "revision": "0"},
             "isCaseOf": [ext("https://example.com/dictionary/0173-1-02-AAA000-001")]},
            {"modelType": "ConceptDescription", "id": "https://example.com/cd/Unreferenced", "idShort": "Unreferenced",
             "description": ls(("en", "A concept no element points to."))},
            {"modelType": "ConceptDescription", "id": "urn:example:cd:minimal"}]), suppl, thumb
    if feature == "multiple-shells":
        sm2 = {"modelType": "Submodel", "id": "https://example.com/ids/sm/interop-0002", "idShort": "Second", "submodelElements": [prop("ItemB", "xs:string", "2")]}
        sm3 = {"_detached": True, "modelType": "Submodel", "id": "https://example.com/ids/sm/interop-0003", "idShort": "OfSecondShell", "submodelElements": [prop("ItemC", "xs:string", "3")]}
        shell2 = {"modelType": "AssetAdministrationShell", "id": "https://example.com/ids/aas/interop-0002", "idShort": "SecondShell",
                  "assetInformation": {"assetKind": "Instance", "globalAssetId": "https://example.com/ids/asset/interop-0002"},
                  "submodels": [mref(("Submodel", sm3["id"]))]}
        return env([prop("ItemA", "xs:string", "1")], extra_sms=[sm2, sm3], extra_shells=[shell2]), suppl, thumb
    raise KeyError(feature)


# ------------------------------------------------------------------ serialisation through aas-core
def sdk(rev: str):
    if rev == "3.0":
        import aas_core3.jsonization as J
        import aas_core3.xmlization as X
        import aas_core3.verification as V
    else:
        import aas_core3_1.jsonization as J
        import aas_core3_1.xmlization as X
        import aas_core3_1.verification as V
    return J, X, V


def build_env(model: dict, rev: str):
    J, X, V = sdk(rev)
    e = J.environment_from_jsonable(copy.deepcopy(model))
    errors = ["%s: %s" % (err.path, err.cause) for err in V.verify(e)]
    if errors:
        raise ValueError("pack document fails aas-core %s verification: %s" % (rev, "; ".join(errors[:5])))
    return e


def to_json_bytes(e, rev: str) -> bytes:
    J, X, V = sdk(rev)
    return (json.dumps(J.to_jsonable(e), indent=2, ensure_ascii=False, sort_keys=False) + "\n").encode("utf-8")


def to_xml_bytes(e, rev: str) -> bytes:
    J, X, V = sdk(rev)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + X.to_str(e) + "\n").encode("utf-8")


R = "http://admin-shell.io/aasx/relationships/"
R_WWW = "http://www.admin-shell.io/aasx/relationships/"
THUMB_REL = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"
CT = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="text/xml"/><Default Extension="json" ContentType="application/json"/>'
      '<Default Extension="pdf" ContentType="application/pdf"/><Default Extension="png" ContentType="image/png"/>'
      '<Override PartName="/aasx/aasx-origin" ContentType="text/plain"/></Types>')


def rels(items: List[Tuple[str, str]]) -> bytes:
    body = "".join('<Relationship Type="%s" Target="%s" Id="R%d"/>' % (t, tg, i) for i, (t, tg) in enumerate(items, 1))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>' % body).encode()


def to_aasx_bytes(parts: Dict[str, bytes], suppl: List[Tuple[str, bytes]], thumb: Optional[bytes], spec=("xml",), www: bool = False) -> bytes:
    """IDTA-01005 Part 5 package: origin -> aas-spec (one part per serialisation in `spec`) -> aas-suppl per
    supplementary file from each spec part; OPC thumbnail. `www` writes the deprecated relationship IRIs."""
    rb = R_WWW if www else R
    root = [(rb + "aasx-origin", "/aasx/aasx-origin")]
    entries: List[Tuple[str, bytes]] = [("[Content_Types].xml", CT.encode())]
    if thumb is not None:
        root.append((THUMB_REL, THUMB_PATH))
        entries.append((THUMB_PATH.lstrip("/"), thumb))
    names = {"xml": "aasx/data.aas.xml", "json": "aasx/data.aas.json"}
    entries += [("_rels/.rels", rels(root)), ("aasx/aasx-origin", b""),
                ("aasx/_rels/aasx-origin.rels", rels([(rb + "aas-spec", "/" + names[k]) for k in spec]))]
    for k in spec:
        entries.append((names[k], parts[k]))
        if suppl:
            d, b = names[k].rsplit("/", 1)
            entries.append(("%s/_rels/%s.rels" % (d, b), rels([(rb + "aas-suppl", p) for p, _ in suppl])))
    for p, data in suppl:
        entries.append((p.lstrip("/"), data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            zi = zipfile.ZipInfo(name, FIXED)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
    return buf.getvalue()


def file_name(feature: str, rev: str, fmt: str) -> str:
    ext_ = {"json": "aas.json", "xml": "aas.xml", "aasx": "aasx"}[fmt]
    return "%s-%s.%s" % (feature, rev.replace(".", "-"), ext_)


def build(out: str = DEFAULT_OUT) -> List[dict]:
    """Write the pack and its manifest; return the manifest entries."""
    os.makedirs(out, exist_ok=True)
    manifest = []
    for feature in ORDER:
        for rev in REVISIONS:
            model, suppl, thumb = model_for(feature, rev)
            e = build_env(model, rev)
            data = {"json": to_json_bytes(e, rev), "xml": to_xml_bytes(e, rev)}
            pf = PACKAGE_FEATURES.get(feature)
            data["aasx"] = to_aasx_bytes(data, suppl, thumb, **(pf or {}))
            for fmt in (("aasx",) if pf else FORMATS):
                name = file_name(feature, rev, fmt)
                with open(os.path.join(out, name), "wb") as f:
                    f.write(data[fmt])
                manifest.append({"file": name, "feature": feature, "revision": rev, "format": fmt,
                                 "sha256": hashlib.sha256(data[fmt]).hexdigest(),
                                 "spec_parts": list((pf or {}).get("spec", ("xml",))) if fmt == "aasx" else [fmt],
                                 "supplementary": [p for p, _ in suppl] if fmt == "aasx" else [],
                                 "thumbnail": THUMB_PATH if (fmt == "aasx" and thumb is not None) else None})
    doc = {"pack": "aas-interop test pack", "version": "1.0.0", "revisions": list(REVISIONS), "formats": list(FORMATS),
           "features": [{"key": k, "title": FEATURES[k][0], "exercises": FEATURES[k][1]} for k in ORDER], "files": manifest}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write("\n")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    m = build(a.out)
    print("pack: %d files in %s" % (len(m), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
