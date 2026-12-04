---
name: aas-security
description: Asset Administration Shell security expertise. TWO distinct topics that must be kept separate. (1) IDTA-01004 Part 4 (v3.0.2, current v3.1) defines an ABAC-based Access Rule Model (DEFATTRIBUTES / DEFACLS / DEFOBJECTS / DEFFORMULAS / AccessPermissionRule, serialised in BNF or JSON Schema) consuming signed JWT bearer access tokens (RFC 7519); it leaves the authentication flow open (OAuth 2.0 / OIDC named as usable examples) and does not specify a data-bound signing format (v3.1 points to the IDTA-01002 v3.2 /$signed JWS endpoints). (2) Production auth patterns for AAS REST APIs (OAuth 2.0 / OIDC Bearer, mTLS, API keys, JWS/XMLDSig signing of content) are IETF/W3C standards adopted by AAS deployments, not specified by IDTA-01004. Use this skill when the user designs the auth layer for an AAS deployment, integrates with Keycloak / Azure AD / Okta, debugs 401/403, asks "how do I expose this submodel only to authorised partners", signs an AASX, or maps ESPR/DPP access categories onto AAS. Trigger on: IDTA-01004, AAS auth, AAS ABAC / RBAC, Access Rule Model, DEFATTRIBUTES/DEFACLS/DEFOBJECTS/DEFFORMULAS, AASX signing, mTLS for AAS, AccessControl / the removed AAS security attribute, DPP tier integration. ALSO covers everything v3.1 added and the earlier text lacks: the security objectives (incl. the SHALL to detect lost updates and malicious rollbacks, which is the normative hook for any version history), the NORMATIVE no-existence-oracle rule (authenticator feedback SHALL NOT + error-handling SHOULD NOT - the citation behind 404-not-403), default-deny with NO explicit DENY in the model (DISABLED is not DENY), formula errors failing CLOSED, ROUTE matching rules, the RIGHTS<->HTTP mapping being only indicative here and normative in IDTA-01002, upsert rights depending on resource existence, FILTER/FILTERLIST with recursive parent visibility, GLOBAL(ANONYMOUS) for DPP QR scanning per IEC 61406, RFC 9068 token claims, the auditable-event vocabulary (S1-S4, A1-A3 AASInformationCreate/Update/Delete), the /$signed endpoint living in Part 2, Secure Asset Binding (globalAssetId<->asset is unprotected, IEEE 802.1AR), the IEC 62443 FR1-FR7 requirements mapping annex, the DPP annex being a PLACEHOLDER in v3.1 and SUBSTANTIVE in v3.2 (verified 2026-12-03: the "no final mapping can be given in public" sentence is gone, and the annex now carries battery access-role examples, an HTTP response-signing proposal and an IEC 62443 mapping), and IEC 63278-3 being SECURITY and upcoming. Trigger also on: auditable events, IEC 62443 mapping, EN 18239, EN 18246, IEC 63278-3, IEC 61406, secure asset binding, $signed, existence oracle, lost updates, malicious rollback, integration patterns IP1-IP4, dataspace AAS.
---

# AAS security

**Verify at source before writing anything technical about IDTA-01004.** The official PDFs
of v3.0.2 and v3.1 (current, July 2026) are vendored at `idta-specs:pdf/IDTA-01004-3-0-2_…pdf`
and `idta-specs:pdf/IDTA-01004-3-1_…pdf` with paged text in `idta-specs:txt/` (sha256 in
`VERSION.json`); the HTML is at `industrialdigitaltwin.io/aas-specifications/IDTA-01004/`. This skill was rewritten
on 2026-07-10 after the previous version conflated IDTA-01004 with production auth
patterns. If you're about to publish a claim about IDTA-01004, WebFetch the spec section
first and cite it inline.

Two distinct topics travel under "AAS security". Keep them separate:

1. **IDTA-01004 Part 4 (Security)** — the AAS-native Access Rule Model (ABAC-based).
2. **Production auth for the AAS REST API** — IETF/W3C standards deployments actually use.

Conflating the two is how "IDTA-01004 defines OAuth / mTLS / RBAC" gets published as a
claim. It doesn't.

---

## 1. What IDTA-01004 actually defines (v3.0.2 and v3.1)

The AAS Access Rule Model is an **Attribute Based Access Control (ABAC)** model. Direct
quote from the "Explanation of the Access Rule Model BNF → General" section of the spec
(v3.0.2 p.40, v3.1 p.55):

> "The AAS Access Rule Model uses Attribute Based Access Control (ABAC), i.e. Attributes
> are used in access rules. By ABAC also Role Based Access Control (RBAC) can be
> implemented by defining role attributes."

### Vocabulary (normative primitives)

- **Attributes**, three flavours:
  - `CLAIM` — from an external Identity Provider's access token
  - `GLOBAL` — request context (time, IP, other environmental facts)
  - `REFERENCE` — drawn from the AAS content itself
- **DEFATTRIBUTES** — named groups of attributes for reuse
- **DEFACLS** — named ACLs binding attribute expressions to rights: `CREATE`, `READ`,
  `UPDATE`, `DELETE`, `EXECUTE`, `VIEW`, `ALL`
- **DEFOBJECTS** — named groups of protected objects: `ROUTE`, `IDENTIFIABLE`,
  `REFERABLE`, `FRAGMENT`, `DESCRIPTOR`
- **DEFFORMULAS** — named boolean expressions that gate rule activation
- **AccessPermissionRule** — composes an ACL, an Object group, and (optionally) a Formula
  into a single normative rule

Verified in the v3.1 BNF (p.48): *`<Right> ::= "CREATE" | "READ" | "UPDATE" | "DELETE" |
"EXECUTE" | "VIEW" | "ALL"`*; object kinds `"ROUTE"`, `"IDENTIFIABLE"` (`$aas` | `$sm` |
`$cd`), `"REFERABLE"` (`$sme`), `"FRAGMENT"`, `"DESCRIPTOR"` (`$aasdesc` | `$smdesc`);
attributes `"CLAIM"`, `"GLOBAL"`, `"REFERENCE"`. The same grammar is shared with the
IDTA-01002 Query Language.

### Serialisation (both normative)

- **BNF grammar** (validated against BNF Playground)
- **JSON Schema** (with pattern validation)

Both representations express identical logic.

### What IDTA-01004 fixes about tokens, and what it leaves open

- **Access tokens: signed JWT bearer tokens.** v3.1 p.46 (same text v3.0.2 p.32): *"AAS
  Security uses signed JWT (JSON Web Token) bearer tokens as Access Tokens, as they are
  defined in RFC 7519."* (This skill said "JWT is not specified in IDTA-01004" until
  2026-10-28; that was wrong.)
- **Authentication flow: open.** v3.1 p.26 (v3.0.2 p.27): *"AAS Security supports any
  authentication flow which provides signed JSON Web Tokens. Even other formats for Access
  Tokens might be used."* and *"Authentication flows like OAUTH 2.0 or OIDC can be used."*
  OAuth 2.0 Client Credentials and OpenID Connect appear as example flows, not as
  requirements. mTLS and X.509 client auth are not specified.
- **Content signing: not native.** v3.1 p.124: *"This document does not specify a native way
  to protect AAS elements with data-bound protection mechanisms such as digital
  signatures."* It points to the API instead: *"…using the /$signed endpoint (IDTA 01002
  [2])"*, and p.126: *"Signing of Identifiables is defined in the REST API specification. …
  Currently plain JWS (JSON Web Signature) is used for signing, which MAY be extended to
  additional formats e.g. JAdES"*. v3.0.2 p.9 only says *"Signatures will be defined in a
  later version of this document."* So: JWS signing of shells / submodels / concept
  descriptions is IDTA-01002 v3.2 (`/$signed`, RS256, embedded payload, `x5c`; IDTA-01002 v3.2 p.77), not IDTA-01004; XMLDSig / XAdES / detached signatures remain deployment
  choices.

### Relationship to the AAS metamodel

**No AAS or Submodel in the 3.x metamodel carries an `AccessControl` / `security`
attribute.** IDTA-01001 v3.0: "REMOVED: Security attribute removed from Asset
Administration Shell, Access Control remains part of the specification" (PDF p.152);
Table 19 (p.171): `AssetAdministrationShell/security` Removed — "the Asset Administration
Shell and its elements are referenced from Security", not the other way round.
aas-core-meta v3.0, v3.1 and v3.2 contain no AccessControl class at all. Access rules live
outside the AAS content (IDTA-01004's Access Rule Model, or the server), and point AT
shells / submodels / elements.

What the V3.0 security-part change log (Part 1 Annex, PDF pp.181-182, 204, 209) also records:
- PDP / PEP / PIP removed: "not part of information model but of server infrastructure
  hosting the Asset Administration Shells"; Certificate, BlobCertificate and
  Security/certificate removed for the same reason (Table 25, p.181).
- `AccessPermissionRule` no longer inherits from Referable nor Qualifiable (its new
  `constraint` attribute substitutes for the qualifiers); `Formula` is now abstract and
  used only in the security part, no longer in Qualifiables; `Formula/dependsOn` removed.
- Security constraints renamed from `AASd-` to `AASs-` (p.204): AASd-010/011 became
  AASs-010 (the property referenced in Permission/permission shall have category
  "CONSTANT") and AASs-011; AASs-009 was removed "since class PolicyAdministrationPoint
  was removed" (Table 27, p.182).
- `PermissionKind` literals are capitalised since V2.0: `Allow`, `Deny`, `NotApplicable`,
  `Undefined` (Table 46, p.209).

Enforcement therefore happens in the server / API gateway using tokens. Label that as
deployment practice, not as "IDTA-01004 says".

---

## 2. Production auth for AAS REST APIs (beyond IDTA-01004)

IDTA-01004 fixes only the token form (signed JWT bearer, §1). Everything else in this
section (claim names, scopes, mTLS, API keys) is IETF/W3C or vendor practice, not
IDTA-normative. Label it that way when writing about it.

### 2.1 OAuth 2.0 / OpenID Connect (Bearer tokens)

The default choice for human-facing and most B2B flows.

```
Authorization: Bearer eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9...
```

Token claims the AAS server typically inspects (become `CLAIM` attributes in an IDTA-01004
rule if you're using the Access Rule Model):

- `iss` — trusted issuer (Keycloak, Azure AD, custom OP)
- `aud` — must match this AAS service's audience
- `sub` — subject identifier
- `scope` — space-separated permissions (e.g., `aas:read submodel:write`)
- `roles` / `groups` — role claims (custom, depends on IdP)
- `org` / `tenant` — multi-tenant key

Production convention (not IDTA-normative):
- Scope tokens like `aas:read`, `aas:write`, `submodel:read`, `submodel:write`,
  `submodel:invoke`, `aas:admin`.
- Role-to-scope mapping happens at the IdP.
- The API gateway enforces; the AAS server is policy-aware but not policy-defining.

### 2.2 mTLS (mutual TLS)

Default for service-to-service in critical / regulated flows (Catena-X, regulator-side
DPP access).

- Each peer presents an X.509 certificate during TLS handshake.
- The server identifies the client by the certificate's Subject / SubjectAlternativeName.
- A CA chain (often a federation CA, like Catena-X's IATP) validates the certificate.
- Role / permission mapping uses CN, OU, or a custom certificate attribute; these become
  `CLAIM` attributes when composed with the Access Rule Model.

Pros: no token lifetime to manage. Cons: certificate lifecycle management is heavier.

### 2.3 API keys

Not in the IDTA spec, but common in commercial AAS Repository deployments.

- Pragmatic for pre-OAuth onboarding, per-user isolation, easy revocation.
- API keys SHOULD travel as `Authorization: Bearer <key>` over HTTPS, matching the
  OAuth wire shape so consumers don't change for the OAuth migration.

---

## 3. Authorisation patterns at the AAS API level

Production convention for scope-to-endpoint mapping (not IDTA-normative):

| Operation | Required scope (typical) | Notes |
|---|---|---|
| `GET /shells` | `aas:read` | List, paginated |
| `GET /shells/{id}` | `aas:read` | Get one shell |
| `POST /shells` | `aas:write` | Create |
| `PUT /shells/{id}` | `aas:write` | Update / replace |
| `DELETE /shells/{id}` | `aas:admin` | Admin-only (typical) |
| `GET /shells/{id}/submodels/{sid}` | `submodel:read` | Get submodel via shell |
| `POST /shells/{id}/submodels/{sid}/submodel-elements/{path}/invoke` | `submodel:invoke` | Execute Operation |
| `GET /shell-descriptors` | `registry:read` | Registry list |
| `POST /shell-descriptors` | `registry:write` | Register a shell |

**Per-resource decisions.** The Access Rule Model in IDTA-01004 allows per-shell,
per-submodel, per-element rules via `DEFOBJECTS` groups. Most production deployments
simplify to per-shell or per-tenant, plus a public/authenticated split at the API
gateway.

---

## 4. AAS content signing (not IDTA-01004; API-level JWS is IDTA-01002 v3.2)

IDTA-01004 specifies no native data-bound signature (v3.1 p.124, §1). The only IDTA-defined
signature is the IDTA-01002 v3.2 `/$signed` JWS (RS256, embedded JSON payload, `x5c`).
Everything below is deployment practice composed from IETF/W3C standards.

### 4.1 AASX signing (XMLDSig + XAdES)

For `.aasx` packages: standard OPC / OOXML signing.

- `_xmlsignatures/` directory holds signature parts.
- OPC relationship `digital-signatures/origin` points at the signature.

Tools: OOXML signing libraries (DocuSign API, OpenSSL + Apache POI,
`System.Security.Cryptography.Xml`).

### 4.2 AAS JSON signing (JWS / JAdES)

For JSON serialisations: detached or attached JWS. Sign a canonicalised JSON payload.

Recommended:
- Canonicalisation: **JCS (RFC 8785)** for deterministic ordering.
- Signing algorithm: **ES256** (ECDSA P-256) or **PS256** (RSA-PSS).
- JWS Compact or JWS JSON serialisation depending on consumer.

### 4.3 Per-element signing (granular)

For sensitive submodels (e.g., a Battery Passport's PCF) sign JUST that submodel
(canonicalise + sign the sub-tree). Lets a verifier check the PCF independent of the
rest of the AAS.

### 4.4 Key management

- **Certificates**: X.509 issued by a recognised CA (sectoral CA like Catena-X IATP, or
  a commercial CA).
- **Key rotation**: include a `kid` in the signature so consumers validate against a
  key from the rotation set.
- **Revocation**: OCSP or CRL distribution points. For offline regulator inspection,
  embed the CRL in the AASX package.

---

## 5. Federation between Registry and Repository

In a federated AAS deployment (Catena-X, DPP), the resolver chain from IDTA-01002 goes:

```
Consumer ──→ Discovery  ──→ Asset-ID → AAS-ID
        ──→ Registry   ──→ AAS-ID → Repository endpoint
        ──→ Repository ──→ AAS content
```

Auth flow:

1. Consumer obtains a token from the trusted IdP.
2. Consumer presents token to Registry → gets descriptor.
3. Consumer presents the same token (or a delegated token) to Repository → gets the
   shell.

Two production federation patterns:

- **Single IdP** (simpler): Discovery, Registry and Repository trust the same issuer.
  The token works for all three.
- **IdP federation** (Catena-X): each Repository may trust a different IdP; tokens are
  exchanged through a trust framework (e.g., IATP).

IDTA-01004 is mechanism-flexible on this. Single IdP is fine for closed deployments;
federation only when crossing organisation boundaries.

---

## 6. CORS, CSP, and other web-platform concerns

Not in the AAS spec. Production essentials:

- **CORS**: AAS REST APIs serving browser-based consumers need CORS headers. Allow only
  expected origins; never `*` for write endpoints.
- **CSP**: serve a Content-Security-Policy for any HTML viewer.
- **Rate limiting**: per-token limits.
- **Audit logging**: every authenticated write should log
  `(timestamp, subject, resource, operation, outcome)`. Required for ESPR / Battery
  Regulation audit trails.

---

## 7. Common attack surfaces

- **Unauthenticated `/description`**: by convention this endpoint is open. Don't put
  behind auth; breaks discovery.
- **Authenticated but unauthorised**: a valid token doesn't imply permission. 401
  (no / bad token) is not 403 (token valid, permission insufficient). Keep them
  separate.
- **IDOR (Insecure Direct Object Reference)**: if `/shells/{id}` doesn't check tenant
  ownership, any authenticated user reads everyone's shells. Scope every query by
  tenant from the token.
- **Tenant isolation**: cross-tenant access should return **404 (not 403)** to avoid
  enumeration. Pin this contract with tenant-isolation property tests.
- **Replay of signed AASX**: a signed AAS from yesterday could be re-presented today.
  Use nonce or timestamp in the signing payload for time-sensitive flows.
- **JWT algorithm confusion**: explicitly pin `alg=RS256` or `ES256`; never accept
  `alg=none`.
- **Long-lived API keys**: rotate. Document the rotation policy for consumers.
- **CORS on write endpoints**: never `*`. Restrict to known partner origins.

---

## 8. Integration with the DPP access model

The 4-tier CIRPASS reference (`Public / Verified / Regulator / Recycler` — see
`dpp-knowledge` §5) is a **stakeholder-category taxonomy** used as reference
architecture. It is not the same as any specific regulation's mandated access model.

**Battery Regulation (EU 2023/1542)** collapses those into three categories, distributed
across Annex XIII Points 1, 2, 3, 4 (Point 2 is shared):
- Public (Point 1)
- Persons with legitimate interest (Points 2 and 4) — the Regulation does not list
  them: Art. 77(9) requires the Commission to adopt implementing acts by 18 August 2026
  specifying who counts and what they may access (EUR-Lex CELEX_32023R1542, Art. 77(9))
- Notified bodies + market surveillance + European Commission (Points 2 and 3)

Textile Passport (in the ESPR delegated-act pipeline) will define its own stakeholder
structure over the same reference architecture.

The mapping to IDTA-01004 rules (production pattern, not IDTA-normative):

| CIRPASS tier | Typical auth mechanism | Sample IDTA-01004 rule |
|---|---|---|
| Public | Anonymous over HTTPS | Rule matching `CLAIM.role=anonymous` on public submodels |
| Verified | OAuth Bearer (operator-issued) | Rule matching `CLAIM.role=operator` on full shell |
| Regulator | mTLS (regulator CA) | Rule matching `CLAIM.iss=eu-regulator-ca` on all submodels |
| Recycler / EoL | OAuth Bearer (registry-issued at take-back) | Rule matching `CLAIM.role=recycler` on recycler-specific submodels |

The token claims become IDTA-01004 `CLAIM` attributes; the rules gate submodels by
attribute. The AAS server enforces at the API gateway (production pattern); the 3.x
metamodel has no AccessControl element on the shell to carry these rules.

---

## 9. Pitfalls and non-obvious rules

- **The spec is mechanism-agnostic on authentication.** Don't cite IDTA-01004 to
  justify a specific auth protocol.
- **RBAC is a special case of ABAC in IDTA-01004.** Implement RBAC by defining role
  attributes.
- **IDTA-01004 fixes the token form, not the protocol.** Signed JWT bearer access tokens
  (RFC 7519, v3.1 p.46); any authentication flow that yields one (v3.1 p.26). No native
  content signing (v3.1 p.124); API JWS is IDTA-01002 v3.2 `/$signed`.
- **There is no AccessControl / security attribute on a 3.x AAS** (removed in V3.0,
  IDTA-01001 v3.0 PDF p.152); enforcement happens in the server / API gateway.
- **401 vs 403 distinction matters.** 401 = no / bad auth. 403 = auth OK but rule
  denies.
- **Cross-tenant 404 vs 403.** When a request is well-authenticated but the resource
  belongs to another tenant, return 404 (not 403) to avoid leaking existence.
- **JWS canonicalisation matters.** Use JCS (RFC 8785) so equivalent JSON produces
  identical signatures.
- **API keys are NOT in the IDTA spec.** Use them for pragmatism; plan the OAuth
  migration.
- **mTLS certificates need lifecycle management.** Auto-renew, monitor expiry, rotate
  on compromise.
- **Auth claims should travel as scopes, not raw roles.** Map roles to scopes at the
  IdP; the AAS service consumes scopes. Decouples IdP role taxonomy from AAS
  permission taxonomy.
- **Don't inline secrets in AAS content.** A Property with value `API_KEY=sk-...` gets
  persisted forever. Use Reference to a secrets manager URL.

---

## 10. Authoritative references

- **IDTA-01004 Part 4 v3.1** (current) and **v3.0.2**, official PDFs vendored at
  `idta-specs:pdf/` (industrialdigitaltwin.org content hub); HTML:
  https://industrialdigitaltwin.io/aas-specifications/IDTA-01004/v3.0.2/
  - Access Rule Model normative section:
    https://industrialdigitaltwin.io/aas-specifications/IDTA-01004/v3.0.2/access-rule-model.html
- **OAuth 2.0** — RFC 6749 (base), OIDC Core (identity). Production auth, NOT in
  IDTA-01004.
- **OAuth 2.0 + mTLS** — RFC 8705 (client auth via mTLS). Production auth, NOT in
  IDTA-01004.
- **JWS** — RFC 7515. Not in IDTA-01004; IDTA-01002 v3.2 uses it for `/$signed`
  (RS256 only, embedded payload). Detached or ES256 JWS is deployment practice.
- **JCS (canonical JSON)** — RFC 8785. Production signing prerequisite.

- **Eclipse FA³ST** — `github.com/FraunhoferIOSB/FAAAST-Service`, Java reference impl
  with Keycloak integration.

---

## Behavioural notes for Claude using this skill

- **When asked "what does IDTA-01004 define"**, always answer: an ABAC-based Access
  Rule Model with `DEFATTRIBUTES` / `DEFACLS` / `DEFOBJECTS` / `DEFFORMULAS` /
  `AccessPermissionRule` primitives, serialised in BNF or JSON Schema. Authentication
  is out of scope.
- **When asked "how do I secure my AAS API"**, separate: (1) what IDTA-01004 defines
  (rules), (2) what auth mechanism to use (OAuth, mTLS, API keys — production choices,
  NOT IDTA-normative), (3) what signing format to use (JWS, XMLDSig — production
  choices).
- **Never claim IDTA-01004 defines OAuth, mTLS, X.509, JWT, or signing formats.** That
  was a known error in the pre-2026-07-10 version of this skill.
- **For DPP integration**, map to the CIRPASS reference tiers (Public / Verified /
  Regulator / Recycler) and note that specific regulations (Battery, Textile) may
  collapse or extend that model. Do not present the 4-tier as "what the Battery
  Regulation defines".
- **For tenant isolation**, insist on 404 (not 403) for cross-tenant access.
- **Verify at source before writing anything technical about IDTA-01004.** WebFetch
  the spec section and cite it inline.

---

# Part 4 v3.1 — the half this skill used to be missing

Added 2026-11-04 from the official **IDTA-01004 v3.1** PDF (cover date 2026-11-04, notice
page "July 2026"; previous version 3.0.2; DOI `10.62628/IDTA.01004-3-1`). Page numbers
below are the PDF's own printed page numbers. Everything in this part is quoted or
paraphrased from that document; where it is quoted, it is marked as a quote.

The sections above describe the Access Rule Model and production auth. v3.1 **doubles the
document**: it adds a security-objectives chapter, a requirements chapter derived from
IEC 62443, an IEC 62443 requirements-mapping annex, a DPP annex, and a set of normative
rules about routes, filters and rights that the earlier text did not carry.

## 0. The document contradicts itself about its own metamodel baseline

- Front matter, "Metamodel Versions" (p.1): Part 1 **3.2**, Part 2 **3.2**, Part 3a 3.1.
- Preamble, "Metamodel Versions" (p.6): Part 1 **3.1**, Part 2 **3.1**, Part 3a 3.1,
  Part 5 3.1.

Two different baselines in one document. The Bibliography (p.168) sides with the front
matter (Part 1 and Part 2 at **3.2**). **Do not cite "Part 4 v3.1 is built on Part 1 3.x"
without saying which page you took it from** — and prefer the Bibliography. The front
matter adds: *"If there are bugfixes of the parts, these SHALL be used."*

## 1. Security objectives (p.32-33) — normative SHALLs worth citing

Three objectives, deliberately **not** ranked: *"The AAS responsible SHOULD consider the
three objectives without predefining their priority and use a risk-based approach"* (p.32).

**The two sentences that matter most for anyone building versioning or an audit trail**
(Availability, p.33):

> "Data represented by the AAS returned via the AAS interface SHALL be current. **It SHALL
> NOT be possible to maliciously hide data stored in an AAS. It SHALL be possible to
> determine whether data is sufficiently recent (lost updates) or data has been
> intentionally removed (malicious rollbacks).**"

Reinforced at FR7 (p.42) — but **as a `Note:`, not normative body text**, and it says
versioning information *"can be used"*, not shall:

> "Note: Versioning of AAS information is described in IDTA 01001 [1]. Versioning
> information can be used by the AAS user application to decide whether the data is still reliable and to
> detect data inconsistencies which MAY have occurred due to an attack (e.g., lost
> updates)."

and "AAS recovery and reconstitution" (p.42-43): the AAS can support the user application
to *"detect whether information provided is current… whether recent updates have been lost
due to denial-of-service (DoS) or AAS recovery or reconstitution after an attack"*, with
the realisation example *"to provide appropriate timestamp or versioning information on the
individual AAS objects"*.

**This is a real normative hook.** A tamper-evident version history is not merely a product
idea: detecting rollback and lost updates is a SHALL in Part 4, and Part 4 points at
versioning as the mechanism. It does **not** specify a chain, a digest or a checkpoint — so
a hash-chain profile is still an own design — but the *requirement it serves* is citable.

Integrity (p.32) also carries: *"Protection against the manipulation of the AAS structure.
It is possible that moving Properties or SubmodelElements between different
SubmodelElementCollections results in incorrect interpretation of the provided data."*

## 2. The no-existence-oracle rule is NORMATIVE — stop calling it a convention

Two separate requirements, both in Part 4 v3.1:

**Authenticator feedback (FR1, p.36):**
> "In case a request sent from the AAS user application to the AAS interface cannot be
> processed, AAS interface SHALL NOT disclose any information that would allow conclusions
> to be drawn about the content or structure of the AAS **nor conclusions on why a specific
> request was rejected.**"
> "Additional information to support trouble shooting or debugging MAY only be made
> available after additional authorization for this function."

**Error handling (FR3, p.39-40):**
> "An AAS constitutes a large aggregation of data and even the acquisition of
> meta-information is considered a potential goal of attackers. **A potential attack is
> sending brute-force trial-and-error requests and using the error codes returned as oracle
> for business relevant information. Examples are information on whether a specific asset
> exists, amount of assets, existence of a specific Submodel.**"

Note the strength difference: authenticator feedback is **SHALL NOT**, error handling is
**SHOULD NOT**. Cite the right one.

Consequences that follow directly:
- A cross-tenant hit returning **404, not 403**, with a body identical to a
  genuinely-absent resource, is the conformant behaviour — and it now has a citation
  instead of being house style.
- Returning a raw `err.message` or a Prisma error code on a 500 is a violation of the
  FR1 SHALL NOT, not merely a hardening nit.
- A verdict that says "excluded" vs "does not exist" in distinguishable ways is an
  existence oracle, however polite the wording.

## 3. Access-rule semantics the earlier section did not carry

### Default deny, and there is NO deny rule
> "Access SHALL only be granted if there is (at least) one access rule which allows the
> requested action on the designated AAS object… **If there is no access rule, the default
> behavior shall be to deny access.**" (p.43)

`<Access>` has exactly two values (p.57-58): `ALLOW` and `DISABLED`. And **`DISABLED` is
not DENY**:
> "This access control list shall not be evaluated and is ignored. This can be used for
> test purposes."

**So the IDTA model has no explicit DENY and no deny-overrides.** It is allow-list only,
with default deny. Any product that implements tenant DENY rules with deny-overrides
precedence has gone beyond the standard — that is legitimate, but it is **not** "the IDTA
access rule model" and must not be described as such.

### Evaluation errors fail CLOSED
> "A formula can use all ABAC attributes defined in the ATTRIBUTES: section of the ACL. **A
> formula referring to undefined attributes shall result in false. Any type of error during
> the evaluation of a formula shall be treated as if the formula resulted in false.**" (p.66)

and (p.122) *"if a conversion or any other operation is invalid, the complete expression
has to be treated as invalid. An error message shall be generated and the result of the
complete expression becomes FALSE, so that the access is not allowed and/or the filter is
empty."*

Combined with default-deny: **false ⇒ no ALLOW fires ⇒ denied**. A rule loader or formula
evaluator that treats an error as "no restriction" inverts the specified behaviour.

### ROUTE matching (new in v3.1, p.64)
A ROUTE literal uses **the URL path part only** — *"The scheme, authority, query part and
fragment identifier are not part of ROUTE matching."* Three rules:
- starts with `/`, does not end with `*` → matches one concrete path
- the literal `"*"` → matches all routes
- ends with `*` → matches all routes with that prefix

### RIGHTS ↔ HTTP is INDICATIVE here, normative in Part 2
Table 7 (p.58-59) maps CREATE/READ/UPDATE/DELETE/EXECUTE/VIEW/ALL to operation verbs and
HTTP methods, but:
> "**The normative operation-level mapping for the AAS HTTP/REST API (per-operation RIGHT
> and ROUTE) is defined in IDTA-01002 § 'Operation to RIGHT Mapping' (annex).
> Implementations of this specification MUST follow that mapping** when evaluating access
> rules against concrete HTTP operations."

The upsert subtlety is spelled out (p.60-61): *"PUT /api/v3/submodels/{submodelIdentifier}
requires CREATE if the addressed submodel does not yet exist and UPDATE if it already
exists."* Same for `POST /api/v3/lookup/shells/{aasIdentifier}`. **The required right
depends on current state, not on the verb** — a static verb→right table is wrong for these
endpoints.

`VIEW` is existence-only (p.60): *"View the existence of an AAS object as ID or idShort.
This does not include access to the value and any other attributes… It is allowed to see,
that a specific Submodel is present, but this does not imply, that access to any
information stored within the Submodel is granted."*

### FILTER / FILTERLIST and recursive visibility (new in v3.1, p.58)
`FILTER` carries one `SecurityQueryFilter`; `FILTERLIST` carries several.
> "For a filter addressing SubmodelElements (Fragment `$sme`), the filter condition SHALL
> be evaluated separately for each SubmodelElement identified by its ID.
> **Visibility is applied recursively to the element hierarchy: a SubmodelElement SHALL be
> returned only if it and all its parent elements are visible.**"

That recursive rule is the one a hand-rolled tier filter usually gets wrong: hiding a
parent must hide the subtree, and showing a child whose parent is hidden is non-conformant.

### ANONYMOUS exists, and the DPP is the stated reason
`GLOBAL(ANONYMOUS)` (p.62) = *"the request does not contain an access token"*, and (p.46):
> "Access rules can also be defined for anonymous access, i.e. no Access Token exists.
> **This is especially important for the Digital Product Passport to be able to scan the
> QRCODE according to IEC 61406 with a normal mobile phone camera.**"

Note **IEC 61406** (not GS1 Digital Link) is the QR standard Part 4 names here.

### Access tokens (p.45-46)
Signed **JWT bearer** tokens per RFC 7519. The required claim set is RFC 9068 §2.2:
`iss`, `exp`, `aud`, `sub`, `client_id`, `iat`, `jti`. *"The specific requirements on 'iss',
'sub' and 'aud' SHOULD be defined by the dataspace policy."*
> "Access tokens used for operations resulting in modification of information or disclosure
> of non-public information provided by the AAS shall use a state-of-the-art,
> cryptographically strong asymmetric signature scheme to authenticate the access token."

Crypto choice is delegated (p.41): *"the latest version of [ENISA Report] or [NIST SP
800-78-5] SHOULD be used as a reference."*

## 4. Auditable events (p.36-39) — a specified event vocabulary

> "The AAS interface SHALL create audit events."

| | Event | When |
|---|---|---|
| S1 | `SecurityUnauthorizedAccessEvent` | any unauthorized access/modify attempt; SHALL carry the origin (network source, subject name) and the target AAS object |
| S2 | `SecurityIdentityConfigChange` | identity config changed (own credentials, trusted 3rd parties) |
| S3 | `SecurityAccountConfigChange` | account changes |
| S4 | `SecurityAccessRuleConfigChange` | access rules changed |

Accountability events, *"If accountability is a concern"*, each SHALL say which AAS object
is affected and whether the operation succeeded:

| | Event |
|---|---|
| A1 | `AASInformationCreate` — addition of new information (AAS, Submodel, SubmodelElement) |
| A2 | `AASInformationUpdate` |
| A3 | `AASInformationDelete` |

Plus: *"Each auditable event SHALL contain a time stamp of the event with precision at
least to seconds"* (p.37); non-repudiation — each event shall carry enough to determine
which AAS user application acted (p.39); and *"Auditable events (Auditable Events) SHALL be
provided in a machine processable format"* (p.42). Audit log accessibility is only a MAY/P:
*"can be made available via the AAS interface, e.g., as a dedicated Submodel"* (p.42).

**If you are building a change log over AAS content, these are the event names to use.**
Inventing `modelUpdated`/`versionCreated` when A1/A2/A3 exist is gratuitous divergence.

## 5. Signing: Part 4 still does not specify it

> "**This document does not specify a native way to protect AAS elements with data-bound
> protection mechanisms such as digital signatures.** The AAS interface includes a basic
> way to protect the integrity and authenticity of information exchanged… using the
> **`/$signed` endpoint (IDTA 01002)**." (p.123)

Scope line (p.6): *"Identifiables (i.e. Asset Adminstration Shells, Submodels and Concept
descriptions) can also be signed by the additional endpoint `/$signed`, as described in the
REST API specification."*

Outlook (p.125): *"Signing of Identifiables is defined in the REST API specification. This
MAY be extended to SubmodelElements or other parts of Identifiables. **Currently plain JWS
(JSON Web Signature) is used for signing**, which MAY be extended to additional formats
e.g. JAdES… In addition AASX packages can be signed."*

So: **JWS is the current standard choice** (matches common practice), the standard place to
expose it is `/$signed` in **Part 2**, and per-element signing is explicitly a future item.
Part 4's own suggestion for today is to store a signed PDF/XML as a SubmodelElement value,
or detached signatures in a Property (p.123) — i.e. payload-level, not metamodel-level.

## 6. Secure Asset Binding (p.124) — the unprotected join

> "The association between AAS and asset depends on the correctness of the globalAssetId
> (or specificAssetIds) information stored in the AAS. **This association is unprotected
> and is subject to attack on the side of the AAS as well as on the side of the asset
> (e.g., tampered data carrier).**"

Proposed direction: IEEE 802.1AR Secure Device Identities (IDevID), either by putting the
device's IDevID certificate into the information model or by defining a Submodel for
802.1AR. **Nothing is specified yet.**

Anyone anchoring a passport to a physical carrier (QR, NFC, RFID) should read this as: the
standard itself says the AAS↔asset binding is the weak link, and offers no mechanism today.

## 7. The DPP annex (new in v3.1) — and what it does NOT say

p.126 lists all **eight** CEN/CENELEC standards (18216, 18219, 18220, 18221, 18222, 18223,
18239, 18246), then:

> "This annex specifies how the requirements as specified in **EN 18239:2026** … and
> **EN 18246:2026** … are mapped or realized in the context of an Asset Administration
> Shell (AAS) system.
> **The two standards above are expected to be released in September 2026. Until then no
> final mapping and explanations can be given in public.**"

**That is the whole annex — in v3.1.** It is a placeholder there. Three things follow,
all of them **scoped to v3.1 and superseded in v3.2**; see the correction below.

1. **An IDTA source confirming EN 18239 and EN 18246 were unreleased** as of this document.
   Anyone claiming conformance to Module 3 (access rights) or Module 7 (authentication /
   reliability / integrity) is claiming against an unpublished standard.
2. The AAS↔DPP security mapping **does not exist yet in public**. Do not cite "the IDTA DPP
   security annex says…" — there is nothing to cite beyond the sentence above.
3. When those ENs land, this annex is where the AAS mapping will appear. Watch it.

## 8. IEC 63278-3 is SECURITY, and it is upcoming

> "This document is the base for the upcoming **IEC 63278-3 'Security of the Asset
> Administration Shell'**. IEC 63278-3 uses the explained concepts of access token together
> with the grammar for access rules." (p.125)

Settles two recurring errors: 63278-3 is **security**, not "integration patterns"; and it
is **upcoming**, so no conformance can be claimed against it. (Part 4 also notes p.3 that
definitions were taken from IEC 63278-1:2023 and IEC 63278-3 where available.)

## 9. Requirements + the IEC 62443 mapping annex (new in v3.1)

The requirements chapter is organised on the seven IEC 62443 foundational requirements —
FR1 Identification and authentication control, FR2 Use control, FR3 System integrity,
FR4 Data confidentiality, FR5 Restricted data flow, FR6 Timely response to events,
FR7 Resource availability — *"derived from the foundational requirements given for systems
and components in IEC 62443-3-3 and IEC 62443-4-2 respectively"* (p.34).

The annex (Tables 12-18, p.126-135) scores each 62443 requirement against IDTA 01001/01002/
01003-a: **Y** applies and is addressed here, **N** does not apply, **P** partially (rest
left to other standards or the implementation). Useful as a ready-made posture checklist.

Worth knowing which came out **N** (i.e. explicitly out of scope of the AAS specs, left to
the implementation): wireless access/use (1.6, 2.2), password strength (1.7 — *"AAS
interface does not define password-based authentication"*), unsuccessful-login lockout
(1.11), session lock (2.5), concurrent session control (2.7), audit storage capacity and
protection (2.9, 2.10, 3.9 — *"AAS does not define audit storage"*), malicious code (3.2),
deterministic output (3.6), boot integrity (3.14), information persistence (4.2), network
segmentation / zone boundary (5.1, 5.2), resource management / backup / emergency power /
network config / component inventory (7.2, 7.3, 7.5, 7.6, 7.8).

**Citing an "N" row is the honest way to say "the AAS standards do not cover this".**

## 10. Context chapters also new in v3.1

- **Integration Patterns IP1-IP4** (p.22-23): "Build My Own", "Buy and Use",
  "Access to External", "Sell But Still Access" — who defines the IdP, the token and the
  claims, and who proposes the rules, in each. Useful vocabulary for a partner
  conversation about whose access rules govern a shared AAS.
- **Dataspaces** (p.20-22), incl. an explicit gap list: *"Until now no common AAS
  specifications for the following concepts are published"* — how to find AAS registries of
  dataspace members, and how to find concept repositories.
- **Exchange of access rules** (p.122-123): the serialisations exist so a supplier can hand
  an operator a proposed rule set. *"The support of both is optional and not mandatory. The
  JSON schema serialization is recommended."*
- **Repository vs registry** (p.12): the same rules apply to both; for a registry they
  govern the descriptors, so a rule set can be copied from repository to registry.



## CORRECTION — the v3.2 DPP annex is NOT a placeholder (verified 2026-12-03)

Everything above about the DPP annex describes **v3.1**. Checked against the
official **IDTA-01004 v3.2** PDF, the placeholder is gone and the annex is real.
Anyone repeating "the IDTA DPP security annex is a placeholder" is now wrong.

What v3.2's annex actually says, and the three things to carry from it:

1. **It is explicitly informative, and it says so about itself.** Verbatim:
   "This informative annex describes how an Asset Administration Shell (AAS)
   system can support DPP access control, data authenticity, change history, and
   recovery… The access rules and workflows are **examples**. The HTTP
   response-signing approach is a **proposal in this annex, not an established
   AAS API convention or a requirement attributed to EN 18239 or EN 18246**.
   Conformity with the referenced standards requires a separate assessment."
   So it still cannot carry a conformance claim — but for a different reason
   than before. Cite it as a mapping proposal, never as a requirement.
2. **It carries worked battery access examples.** EXAMPLE 14 maps the Battery
   Passport roles onto the Access Rule Model: "public" has the same semantics as
   `ANONYMOUS`; `BatteryCategory` and `BatteryMass` are public;
   `DateOfPuttingIntoService` is not. It also states the practical reason to
   write rules **per Submodel**: "it cannot be guaranteed that the idShort of
   properties are unique across different Submodels" — the idShort-not-unique
   bug class, in the spec's own words.
3. **Its source for the battery roles is NOT the Commission's guidance.** It
   cites "BatteryPassport-ready DataAttribute Longlist V1.3" and lists the roles
   as "public", "persons with legitimate interest", "Notified bodies, market
   surveillance authorities and the Commission", "persons with a legitimate
   interest and the Commission". The Commission's own Guidance V4 of
   19 November 2026 instead yields, measured over all 71 data points: public
   (45), "persons with legitimate interest (individual battery)" (21),
   "persons with legitimate interests, notified bodies, MS authorities and COM"
   (4), and "notified bodies, MS authorities and COM" (1). **The fourth role
   differs.** When the two disagree, the Commission's guidance is closer to the
   Regulation and IDTA's is a mapping exercise — but neither is law; Annex XIII
   of Reg. (EU) 2023/1542 is.

v3.2 also still says Part 4 **does not define audit storage**, and its IEC 62443
mapping marks audit storage as not met — which is the opening the persistence
thesis relies on, and it survives the v3.1→v3.2 change.

## Sourcing note

Everything in this part came from reading the v3.1 PDF end to end on 2026-11-04. The file
is already recorded in `VERSION.json` (Part 4 v3.1, sha256 `5fddd4c1f718…`, 4743310 bytes,
retrieved 2026-10-28) — it was on disk before this part was written; nobody had read its
new chapters into the skill. Page numbers above are the PDF's printed page numbers. They do **not**
sit at a constant offset from the physical page index of the paged text extraction — the
drift was measured at 0, +1 and +2 at different points in the document, so never convert
between the two arithmetically. The eval suite (`evals/evals.json`, items 016-051) cites
the **physical** page of `idta-specs:txt/IDTA-01004-3-1_…txt`, which is what
`tools/run-evals.py` verifies.
