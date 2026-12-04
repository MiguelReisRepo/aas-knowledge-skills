---
name: aas-submodel-templates
description: The backbone map of IDTA Submodel Templates — which template solves which job, the IDTA numbering (02002 Contact Information, 02003 Technical Data, 02004 Handover Documentation, 02006 Digital Nameplate, 02008 Time Series, 02011 Hierarchical Structures/BoM, 02014 Functional Safety, 02017 Asset Interfaces Description, 02018 Maintenance Instructions, 02020 Capability Description, 02023 Carbon Footprint, 02035 Digital Battery Passport, 02056 Data Retention Policies, 02099 Digital Product Passport), where the official PDFs live, and the authoring discipline that applies to EVERY template (read the official PDF first; version-pair the submodel semanticId with its elements; satisfy the mandatory-cardinality set). Use this skill when the user asks which submodel template to use for a job, mentions an IDTA-02xxx number, wants an overview of published templates, starts modelling a NEW submodel type that has no dedicated skill yet, or asks how templates relate to each other (Nameplate vs DBP Part 1, Technical Data vs DBP Part 4, BoM vs DPP). Dedicated deep skills exist for some templates (aas-bom for 02011; dpp-aas-compliance for 02099/02035/02023) — route there when the work is inside one of those.
---

# IDTA Submodel Templates — the backbone map

One AAS = one shell + N submodels, and each submodel SHOULD instantiate a
published IDTA Submodel Template so consumers can interpret it by semanticId
instead of by out-of-band agreement. This skill is the MAP: what exists, what
each is for, and the discipline that keeps an instance conformant.

## Routing — dedicated skills first

| Working on | Go to |
|---|---|
| BoM / component hierarchy / IDTA-02011 | **[[aas-bom]]** (bundles the official PDF — mandatory read) |
| DPP / battery passport / ESPR mapping (02099, 02035, 02023) | **[[dpp-aas-compliance]]** + [[dpp-knowledge]] |
| Metamodel types, References, Entities | [[aas-knowledge]] |
| AASd-*/AASc-* constraints, engine failures | [[aas-validation]] |

| Is element X of template Y mandatory? JSON vs PDF cardinality | **[[aas-template-registry]]** |

For any template WITHOUT a dedicated skill, this skill + the official PDF is
the path. Never author from memory of a template.

## ⚠ The universal rule — the official PDF decides, every time

Before authoring, editing, reviewing, or signing off ANY template instance:

1. **Dedicated skill exists** → invoke it; read its bundled PDF (its rule).
2. **No dedicated skill** → get the official PDF and read the data-model
   section + examples in full:
   - The official repository: github.com/admin-shell-io/submodel-templates
     (`published/<Template>/<version>/` holds the PDF and the template JSON).
   - Or the IDTA content hub: industrialdigitaltwin.org → Content Hub →
     Submodel Templates.

A summary (including this skill) is a map, not the law. If this table and a
PDF disagree, the PDF wins — then fix this skill.

**JSON versus PDF.** Each published template ships a JSON and a PDF in the same
folder, both official ("officially released and registered by IDTA", repository
README). The README states no precedence, but the PDFs' Annex A boilerplate does: the
tables "do not convey all information on Submodels and SubmodelElements. For this
purpose, the definitive definitions are given by a separate file in form of an AASX
file of the Submodel template and its elements" (e.g. IDTA 02010-1-0 p.19; in 77 of
the 79 PDF texts on disk). They disagree on 127 element cardinalities
across 103 template versions. For element-level
questions (mandatory or optional, which PDF page) use **[[aas-template-registry]]**:
JSON card, PDF card with page, effective value (the less strict when they diverge;
a project decision, not IDTA's) and prose rules with literal quotes. Several JSON files per
version exist (Template, Sample, `_forAASMetamodelV3.1`, `without_examplevalues`):
check which one you compared before reporting a divergence.

## Commonly used published templates (verified against the official folders)

| IDTA | Template | Latest published version (official folder, checked 2026-10-27) | The job it solves |
|---|---|---|---|
| 02002 | Contact Information | 1-0 | Reusable contact/address block (manufacturer, support). Nameplate 3.0 does NOT nest it: Nameplate's mandatory address is `AddressInformation`, an SMT drop-in (see 02006). |
| 02003 | Technical Data | 2.0.1 (03-11-2025, bug fix of 2.0 of 26-03-2025) | Generic frame for technical properties: GeneralInformation, ProductClassifications, TechnicalProperties (free-form, ECLASS/IEC-CDD-classified), FurtherInformation. |
| 02004 | Handover Documentation | 2.0.1 (2025-11-03, bug fix of 2.0 of 2025-06-11) | VDI 2770 document handover: Document/DocumentVersion/DocumentClassification + File attachments. |
| 02006 | Digital Nameplate | 3.0.1 | THE identification submodel (nameplate directive compliance): ManufacturerName, ProductDesignation, AddressInformation, OrderCodeOfManufacturer, optional YearOfConstruction, markings. 3.0 renamed SMC ContactInformation → AddressInformation (SMT drop-in "Address Information"), made YearOfConstruction [1]→[0..1] and OrderCodeOfManufacturer [0..1]→[1] (3.0.1 PDF Annex p.20). → [[aas-nameplate]]. |
| 02008 | Time Series | 1.1 (2023-03-01; 1.0 was "Used for development only. No official version published", p.2; bug-fix folder 1/1/1) | Time-series data in segments (internal/linked/external): metadata + records. For sensor histories and telemetry batches. |
| 02011 | Hierarchical Structures (BoM) | 1.1 (2024-06-14): the adaptation to Metamodel V3 — "May contain breaking changes corresponding to the Metamodel" vs 1.0 (1.1 PDF p.2) | Component hierarchies via EntryNode/Node Entities + HasPart/IsPartOf/SameAs. → **[[aas-bom]]**. |
| 02014 | Functional Safety | 1-0 | Safety-relevant device data (PL/SIL parameters) for machine-safety engineering. |
| 02017 | Asset Interfaces Description | 1.2 (05.10.2026; 1.0 19.01.2024, 1.1 15.04.2026) | Describes the asset's OT/IT interfaces (endpoint metadata, W3C-TD-style) so a consumer can CONNECT to the live asset. |
| 02018 | Maintenance Instructions | 1-0 | Structured maintenance activities, intervals, roles. |
| 02020 | Capability Description | 1.0 (April 2026, first release) | Machine-interpretable CAPABILITIES ("what can this asset do": e.g. drilling with parameters), the capability→skill/operation realization chain. NOTE: the number is 02020 — do not cite "02007" for capabilities. |
| 02023 | Carbon Footprint | 1.0 (25.03.2025; bug-fix folders 1/0/1 and 1/0/2, newest 1.0.2) | PCF declaration: calculation method, lifecycle phases, CO2eq values. 1.0 removed the Transport Carbon Footprint and moved the IRDIs from ECLASS 13 to ECLASS 15 (p.2). Feeds DPP/ESPR carbon disclosure. → [[dpp-aas-compliance]]. |
| 02035 | Digital Battery Passport | Parts 02035-1 … 02035-7, 1.0 (Feb 2026). Newest published (registry 2026-10-28): Parts 1/2/3 1.1.0, Parts 4/5/7 1.0.2 (Part 5 Aug 2026; Parts 4 and 7 JSON bug fixes on the 1.0.1 PDF of May 2026), Part 6 1.0.1 (May 2026) | The first live regulated DPP (EU 2023/1542): 02035-1 Digital Nameplate, -2 Handover Documentation, -3 PCF, -4 Technical Data, -5 Product Condition, -6 Material Composition, -7 Circularity. → [[dpp-aas-compliance]] §8. |
| 02056 | Data Retention Policies | 1.0 (2024-06-14) | Declares retention horizons for the data an AAS carries — the AAS-side hook for EN 18221 retention duties. |
| 02099 | Digital Product Passport | Part 1 (02099-1): 1.0 (28.05.2026), 1.0.1 bug fix (08.07.2026) | DppMetadata: the ESPR-DPP anchor submodel (identifiers, responsible operator, links). → [[dpp-aas-compliance]]. |

(The IDTA list is larger — this table is a commonly used subset. For anything else, pull the PDF from the
content hub and apply the same discipline.)

## Cross-template pitfalls (each one has bitten a real project)

1. **Version pairing** — a submodel's declared semanticId version and its
   ELEMENTS' semanticIds must come from the SAME template version. A Nameplate
   declaring `zvei/nameplate/2/0/Nameplate` whose URIOfTheProduct carries the
   3.0 IRDI (`0173-1#02-ABH173#003` instead of 2/0's `0173-1#02-AAY811#001`)
   fails the official engine's template check: it selects the rule set by the
   SUBMODEL's semanticId, then matches elements by THEIR semanticIds. Upgrade
   or downgrade as a set, never element-by-element.
2. **Mandatory-cardinality completeness** — the engine's template layer checks
   `[1]`/`[1..*]` elements by semanticId ("found 0 elements with semanticId X,
   but at least 1 required"). An empty-but-present mandatory element fails
   differently ("cannot convert: no value") — presence does not satisfy the
   check, a VALUE does. Do not fabricate missing values to pass; source them or
   report the gap.
3. **semanticId format families** — templates mix IRI-form
   (`https://admin-shell.io/...`) and ECLASS IRDI-form (`0173-1#02-XXXnnn#vvv`)
   semanticIds; the exact string (casing, version suffix) is normative. Verify
   against the PDF table, never from memory (a production app once shipped
   `IEC61360` for `Iec61360/3`).
4. **ConceptDescriptions need a definition** — an emitted CD with an IEC 61360
   data spec MUST carry `definition` (AASc-3a-008). Fallback: the
   preferredName text. (Keep it in every emit path, XML and JSON alike.)
5. **SML metadata** — mapping template elements into an editor/serializer must
   carry `typeValueListElement`/`valueTypeListElement`/`semanticIdListElement`
   or lists of Property serialize as SMC-typed → AASd-108.
6. **Template drift** — local template definitions rot as IDTA revs. Sync
   against the official JSON/PDF (the manifest pins sha256 per doc) before
   trusting an app-side template.


