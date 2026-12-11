---
name: eu-dpp-registry
description: The EU Digital Product Passport Registry as it actually works — Commission Implementing Regulation (EU) 2026/1778 of 16 July 2026 (the binding implementation arrangements: the registry's nine components, verified economic operators and value chain actors, the registered list of verified DPP service providers, registration and what the Commission validates automatically, the qualified-sealed proof of registration with a hash and a Commission timestamp that expires after 90 days, the 10-year default retention, the normative semantic repository, and the log system), plus the Commission's free EUPL-1.2 artefacts (SHACL shapes per access tier, SKOS controlled vocabularies, JSON Schemas, JSON-LD contexts and conformance fixtures for batteries and the EVB/IND/LMT subgroups), the OpenAPI submission surface, the enrolment reality (EU Login, QSeal from a QTSP, PAdES), and the Commission's own battery data-point guidance with all 71 data points. Use whenever the work touches registering a DPP, the EU registry's API or semantic repository, which actor may do what in the registry, proof of registration, DPP service providers, access tiers, or "what does the Commission check for me and what must I still prove myself".
---

# The EU DPP Registry

The registry stopped being a plan. It went live on 20 July 2026, it has binding
implementation arrangements, and the Commission now publishes machine-readable
validation artefacts for free. This skill is the registry side of the DPP system.

Companion to [[dpp-knowledge]] (the regulatory framework and the CIRPASS
architecture) and [[dpp-aas-compliance]] (the AAS realisation and the field
mapping). Where those two disagree with this one about the registry, **this one
wins** — they were written before 2026/1778 and the artefacts existed.

> **The rule of this skill.** Everything below is quoted from a primary source
> that is bundled in `sources/` or named with its exact publication date. The
> registry changes fast: the user guide went v1.01 → v1.03 → V3 in two months.
> **Re-verify the version before citing an operational detail.**

---

## 1. The binding act — Implementing Regulation (EU) 2026/1778

**COMMISSION IMPLEMENTING REGULATION (EU) 2026/1778 of 16 July 2026 laying down
the implementation arrangements for the digital product passport registry set up
under Regulation (EU) 2024/1781**, adopted under ESPR Art. 13(5). Bundled:
`sources/eur-lex/CELEX_32026R1778.html`. 24 articles.

### 1.1 The registry is nine things (Art. 3), verbatim

> "(a) a website providing a secure user interface for economic operators, value
> chain actors, competent national authorities and customs authorities to access
> the registry; (b) **an API for registering the digital product passport and
> receiving information from the registry**; (c) **a verification platform to
> confirm and verify the existence and completeness of the digital product
> passports**; (d) a scheme for generating unique registration identifiers;
> (e) a storage component for at least the unique identifiers and the commodity
> codes for products intended to be placed under the customs procedure 'release
> for free circulation'; (f) **a list of verified digital product passport service
> providers registered in the registry**; (g) a semantic repository; (h) a log
> system; (i) identification and authorisation schemes for registry users."

Two consequences people get wrong:
- **(c) means the Commission validates for free.** Anyone planning to sell
  "we check your DPP against the delegated act" is competing with a public
  platform, by law.
- **(f) means "DPP service provider" is a registrable, verified role** with a
  public list. Recital 4 places it among value chain actors "(such as **digital
  product passport service provider**, repairer, refurbisher, remanufacturer,
  recycler)".

### 1.2 Who may act (Arts. 2, 4, 5, 19)

| term | Art. | meaning |
|---|---|---|
| verified economic operator | 2(5), 4 | an operator that completed identity verification |
| value chain actor | 2(6) | "a natural or legal person, other than the economic operator, that performs activities in the value chain of a product requiring a digital product passport… such as a repairer, refurbisher, remanufacturer or recycler" |
| verified value chain actor | 2(7), 5 | the same, after verification. "Only verified value chain actors…" may act |
| third party on behalf of | 8(2), 19(4) | "Where Union law provides for a third party to perform actions in the registry on behalf of the actors… such third party, once verified according to Article 19(4), will be allowed to perform registration actions" |

Verification requires **a qualified electronic seal supported by a qualified
certificate for electronic seals, issued by a qualified trust service provider
pursuant to Regulation (EU) No 910/2014**, or a qualified electronic attestation
of attributes under Union law. That is the real barrier to entry, for operators
and for anyone acting for them.

### 1.3 Registration, and the five things checked for free (Art. 8)

Registration happens "either through the secure user interface… or through the
API" (Art. 8(6)). Then, verbatim, the Commission "shall read the digital product
passport content and automatically confirm":

> "(a) the **semantic conformity** of the data provided…; (b) where relevant,
> **coherence of the mandatory data** to be uploaded in the registry against the
> value of the data provided in the digital product passport; (c) the conformity
> of the digital product passport with the **granularity level** (model, batch or
> item)…; (d) where relevant, the **validity of the commodity code**…; (e) where
> relevant, **the link to the back-up hosted by a digital product passport service
> provider**."

`semantic conformity` is defined in **Art. 2(12)**: all required data elements
present; mandatory and optional elements compliant "as regards **structure,
format, value type, controlled vocabulary and rules on applicability**"; and
capable of "being interpreted consistently by other systems through reference to
the applicable semantic repository".

Granularity rules that bite:
- **Art. 8(3)**: where different Union rules require different granularity, the
  passport is registered "at the **most granular level** required".
- **Art. 8(4)**: an item-level passport **shall link** the batch and model
  identifiers where those designs exist. **Art. 8(5)**: a batch-level one links
  the model identifier.

### 1.4 Proof of registration — the free qualified anchor that expires (Art. 9)

The single most useful provision in the whole act. An operator (or a third party
on its behalf) "shall be able to generate, **at any given time**, proof of
registration", which "shall serve as **evidence, including vis-à-vis third
parties**, that the registration obligation… has been fulfilled". It is a secure
electronic document containing at least:

> "(a) the unique product identifier; (b) where relevant, the commodity code;
> (c) the name and identity of the verified economic operator responsible…;
> (d) the date and time of the registration for the latest version… **validated by
> an electronic time stamp of the Commission**; (e) **a hash of the version of the
> digital product passport** for which the proof is generated."
>
> "Proof of registration shall be **guaranteed by means of a qualified electronic
> seal** as provided for in Article 38 of Regulation (EU) No 910/2014."
>
> "That proof **shall remain available for a period of 90 calendar days** from the
> date of its generation."

`hash of the version of the digital product passport` is defined in **Art. 2(16)**
as "the output generated from the relevant electronic data using a cryptographic
algorithm from the relevant version of the digital product passport".

**Why this matters more than it looks.** An independent, qualified-sealed,
officially timestamped integrity anchor for a passport version already exists and
costs nothing. Nobody needs to invent RFC 3161 plumbing or a ledger to anchor a
version. **But the proof evaporates after 90 days**, it covers the registered
version only, and it says nothing about whether a value is true. Anyone who needs
to show, years later, that a history is complete and unchanged must **harvest and
retain those proofs themselves** — and chain them, because a set of unordered
proofs does not prove the absence of an omitted version.

### 1.5 Versioning, logs and a real retention number (Arts. 10, 14)

- **Art. 10(1)**: every change to registration data — "creation, modification and
  deletion" — "shall be logged in the log system… and reflected in the status of
  the registration".
- **Art. 10(2)**: "The registry shall support the **versioning** of the registered
  data, and store a timestamp of the Commission for each update."
- **Art. 10(3)**: where Union law gives no duration, registration data "shall be
  **deleted automatically from the registry 10 years after registration**";
  otherwise the retention aligns with the passport's period of availability.
  **This is the only hard retention number in the DPP corpus.** It is for the
  registry's data, not the passport's.
- **Art. 14**: the Commission runs the log system and "shall ensure the creation
  of a complete, accurate and reliable audit trail", logging access and
  authentication, data modifications, administrative actions and data exchange.
  Retention: **6 months** for access/authentication, **5 years** for
  administrative actions and data exchange, and **for the duration of the
  registration** for data modifications. Measures "shall, at least, ensure the
  **immutability** and confidentiality of the logs". These logs are made available
  to national and customs authorities — not to the operator.

### 1.6 The semantic repository is normative (Arts. 11, 12)

- **Art. 11(3)**: "**All data contained within a digital product passport shall be
  structured in accordance with the common data models and semantic definitions
  published in the semantic repository.**" Art. 11(4): data models are versioned.
- **Art. 12(1)**: the Commission establishes and maintains it as "an
  **authoritative and machine-readable** source… across all product groups",
  developed per Regulation (EU) 2024/903 (Interoperable Europe).
- **Art. 12(5)(6)(7)**: a search service, "**publicly documented APIs**" serving
  "machine-readable semantic assets", and access "**free of charge**".
- Metadata conforms to **DCAT-AP** (Art. 12(3)).

**Art. 12(2)(a) — read this twice.** The repository shall contain

> "the semantic meaning of data attributes required within a digital product
> passport and **technical specifications for creating, where relevant, typed and
> resolvable links between different digital product passports, and links between
> digital product passport attributes and underlying evidence communicated through
> the product value chain**"

So **links from a passport attribute to the evidence behind it are required by
binding law**. As of the 30 October 2026 artefact release they are **not yet
specified**: the `Semantic Data Guide` and its artefact inventory cover SKOS
vocabularies, SHACL shapes, XSD, JSON Schema and JSON-LD contexts, and contain
nothing about evidence links. Treat this as an open, named gap — not as something
to invent a local convention for.

---

## 2. What the Commission publishes free, and how to use it

From single-market-economy.ec.europa.eu → Digital Product Passport →
**Resources & documentation**. Everything below is **EUPL-1.2** (artefacts) or
**CC BY 4.0** (the guidance), so it may be redistributed with attribution.

| document | date | note |
|---|---|---|
| DPP Registry — User Guide for Economic Operators | **V3, 14 Sep 2026**, 63 pp | supersedes v1.01 and v1.03 |
| DPP Registry — API Integration Guide | 30 Oct 2026, 19 pp | |
| DPP Registry — **OpenAPI Specifications** (zip) | 30 Oct 2026 | 3 specs, EUPL-1.2 |
| DPP Registry — Semantic Data Guide | 30 Oct 2026, 24 pp | |
| DPP Registry — **Semantic Data Artifacts** (zip) | 30 Oct 2026 | 78 files, EUPL-1.2 |
| DPP Registry — Service Account Technical Integration Guide | 30 Oct 2026, 24 pp | |
| DPP Registry — Self-Hosted Authentication Guide | 30 Oct 2026, 28 pp | |
| Digital Batteries Passport — data point by category | **V4, 19 Nov 2026**, 18 pp | CC BY 4.0; see §3 |

### 2.1 The semantic artefacts — the frozen map, already frozen for us

Bundled at `sources/ec-registry/semantic-artifacts/`. Live at
`https://repository.product-passport.ec.europa.eu`, with versioned IRIs
(`…/core/vocabs/instance-status/1.0.0`).

```
core/1.0.0/{contexts,vocabs,shapes,schemas,tests}
product/batteries/1.0.0/{contexts,vocabs,shapes,schemas,tests}
product/batteries/subgroup/{evb,ind,lmt}/1.0.0/{contexts,vocabs,shapes,schemas,tests}
```

- **SHACL shapes split by access tier**: `pub-`, `res1-`, `res2-`, `res3-`
  (`pub-batteries-shapes.ttl`, `res1-…`, and the same per subgroup). They line up
  with the four Annex XIII tiers of the Batteries Regulation.
- **JSON Schemas per tier** (`pub-batteries.schema.json`, `res1/2/3`), **JSON-LD
  contexts**, and **conformance fixtures** under `tests/conforms/`.
- **SKOS controlled vocabularies**: core (granularity level, measurement unit,
  critical raw material, observed characteristic, instance status, information
  type, error codes) and battery (chemistry, chemical symbol, category, status,
  information type, error codes).
- Each vocabulary carries `dct:source` (e.g.
  `http://data.europa.eu/eli/reg_impl/2026/1778/oj`), `owl:versionIRI`,
  `dct:created` and `dct:license` EUPL 1.2.

**House rule applies.** These are the authoritative machine-readable definitions:
pin them **by version**, record their digests, and **never hand-type a term from
them**. A skill or a product that re-types a controlled vocabulary has already
failed — the same rule as [[eclass-irdi]] and [[aas-template-registry]].

### 2.2 The API is a submission surface, not a query surface

`sources/ec-registry/openapi/openapi-dpp-registry-public.yml`, OpenAPI 3.1,
"DPP Registry Service API", EUPL-1.2. Its whole public surface:

```
/api/v1/dpp/product-groups
/api/v1/dpp/submission
```

Verbatim from its description: "Registry accepts **JSON-only submissions
containing between 1 and 100 items for a single product group**. Each item
contains a uniqueProductIdentifier and may include optional common or
product-specific fields defined by the selected request variant."

Two more specs ship with it: `openapi-dpp-dashboard-public.yml` and
`openapi-dpp-common-public.yml`.

### 2.3 Enrolment is a legal-identity process

From the **V3** user guide: a **QSeal from a Qualified Trust Service Provider**
under eIDAS, **embedded in the PDF**, and "Any other change to the file will
invalidate the seal". A trusted list of QTSPs follows the eIDAS framework. A
qualified certificate installed as a software file (`.p12`/`.pfx`) produces only
an advanced signature and **is rejected**.

Consequence for product planning: onboarding has a human, days-long legal step in
it. Any UX that implies "register your passport in one click" is wrong about the
registry.

### 2.4 What the registry stores, and what stays yours

Verbatim, V3 user guide:

> "The DPP Registry does not store the full DPP data. Instead, it records a subset
> of information necessary to identify and access the DPP… The complete DPP data…
> remains hosted and maintained by you, the economic operator (**or a service
> provider you designate**). **You are responsible for ensuring its availability
> and accuracy** throughout the DPP's lifecycle, including any updates over time."

The registration record is "an **authoritative index** for compliance checks,
authorities' search and cross-border enforcement", stored in the Commission's
central repository, "no subscription fee expected". ESPR Art. 13(5): the
registration identifier "shall not be deemed to be proof of compliance".

---

## 3. The battery data points, from the Commission itself

`sources/ec-guidance/EC_Guidance_Digital-Batteries-Passport_data-points_V4_2026-11-19.pdf`
— "Guidance Document: Digital Batteries Passport – data points by category",
**Version 4, 19 November 2026**, DG GROW Unit G2, **CC BY 4.0**.

**71 data points**, each with (1) its number, (2) its name with clarifications in
square brackets, (3) **its legal source in the Batteries Regulation**, (4-6) its
applicability for **EV**, **LMT** and **industrial** batteries — mandatory,
optional, applicable only in certain cases, or "does not have to be
filled/displayed as of February 2027". Roughly 45 public, 26 restricted to
persons with legitimate interests / notified bodies / Member State authorities /
the Commission, and 5 at the notified-body tier. Units and code lists inline:
`[unit Ah]`, `[unit Ω]`, `[%]`, `[3-code list]`, `[code list + "other" with free
text]`, `[min_T °C … max_T]`.

**This replaces the need to buy DIN DKE SPEC 99100 to learn the mandatory field
set** — see the correction in [[dpp-aas-compliance]]. The SPEC still owns the
mapping of fields onto IDTA submodel elements.

### 3.1 Five data points now demand document integrity

The version-4 change list, verbatim: "Data points 43, 47-50: clarification that
different documents are to be linked, and **added a field on their integrity**."

| # | data point | tier |
|---|---|---|
| 43 | EU declaration of conformity (Art. 18) | Public |
| 47 | Part numbers and sources for replacement spares | Restricted |
| 48 | Dismantling information | Restricted |
| 49 | Safety measures | Restricted |
| 50 | Results of test reports proving compliance | Notified bodies / MS / COM |

All now read "[web link(s) to the document(s) and **corresponding integrities**]",
**Mandatory for EV, LMT and industrial**. So a battery passport must carry a
digest beside each linked document from February 2027, and no IDTA template
element is specified for it. Flag the gap; do not invent a local convention.

The guidance says of itself that it "should not be considered as representative of
the European Commission's official position" and does not extend rights or
obligations — so cite it as the Commission's reading, and the Regulation as the
law.

---

## 4. Known pitfalls

1. **Do not repeat "battery registration is not possible".** The v1.03 user guide
   said it, with the reason that "the semantic catalogue for this product group
   has not yet been defined". That catalogue now exists (§2.1). Whether an
   end-to-end submission succeeds is a separate, testable question.
2. **Do not claim there is no API.** Art. 3(b) puts it in the law and the OpenAPI
   specs are published (§2.2).
3. **Do not conflate the registry's logs with the passport's history.** Art. 14's
   audit trail covers registry operations and is served to authorities. The
   passport's own content history is the operator's problem, and the DPP document
   format cannot even express it (see [[dpp-aas-compliance]] on IDTA-02099-1:
   "EN 18223 does not support explicit versioning").
4. **Do not treat the proof of registration as permanent.** 90 calendar days
   (Art. 9(4)).
5. **Do not treat the registration identifier as compliance.** ESPR Art. 13(5).
6. **Do not assume the access tiers are settled.** For batteries, Annex XIII fixes
   tier 1 (public) and tier 3 (notified bodies, market surveillance, Commission),
   but the implementing act under **Art. 77(9) of Regulation 2023/1542 — due by
   18 August 2026 — had not been adopted** as of 2026-12-03; a draft appeared on
   19 October 2026 (Ares(2026)9814179) with feedback closed 16 November 2026.
   Art. 77(1) still applies from 18 February 2027 regardless. So build access
   tiers as **versioned, dated data**, never as code, and record which policy
   version was applied to each decision.
7. **The paid EN 182xx are still paid** — but **Case C-588/21 P** (Grand Chamber,
   5 March 2024) held that harmonised standards "form part of EU law" and that
   there is an overriding public interest in their disclosure, annulling the
   Commission's refusal of access. The EN 182xx are cited in the OJ by
   Implementing Decision (EU) 2026/1736, so a request under Regulation (EC)
   1049/2001 citing that judgment is a lawful route. The judgment formally
   concerned four toy-safety standards and did not rule out copyright in general.

Related: [[dpp-knowledge]], [[dpp-aas-compliance]], [[aas-validation]],
[[eclass-irdi]], [[aas-template-registry]].
