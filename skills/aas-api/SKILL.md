---
name: aas-api
description: Asset Administration Shell REST API expertise — the official IDTA-01002 v3.1.2 API surface across 15 services (AAS / Submodel / ConceptDescription Repository + Registry + Discovery + AASX File Server + Bulk + Async + Description + Serialization) with 224 endpoints catalogued, the $-modifier pattern for content negotiation ($value, $metadata, $reference, $path), service profiles (read-only / minimal / full / cursor pagination), Base64URL identifier encoding, error response shape (Result with messages), pagination via Cursor, authentication patterns, and integration with the AAS metamodel. Use this skill whenever the user works with the AAS REST API, designs an AAS Repository / Registry / Discovery service, consumes an existing AAS server, debugs an HTTP request against an AAS endpoint, reads or writes AAS-spec OpenAPI, or asks about a specific URL pattern like `/shells/{aasIdentifier}/submodels`. Trigger when the user mentions IDTA-01002, "AAS API", "AAS Repository", "AAS Registry", "Discovery service", "Submodel Repository", "AASX File Server" REST, or pastes any URL fragment matching the spec.
---

# AAS REST API

The canonical IDTA-01002 Part 2 v3.1.2 API surface. **15 service APIs,
224 endpoints, 4 content-modifier patterns ($value, $metadata, $reference,
$path).** This skill catalogues all of them and gives the common patterns
you'll actually use.

Companion to `aas-knowledge` (the metamodel) and `aas-validation` (the
constraints): this one is the WIRE protocol — what URLs to hit, what
shapes go in + out, what status codes to expect.

The 224 endpoints in §3 are extracted from the **official OpenAPI YAML**
at `github.com/admin-shell-io/aas-specs-api` (`Entire-API-Collection/V3.1.yaml`).
This is the same source SwaggerHub renders from. **Re-verified 2026-10-28** on the
tag `v3.1.2` copy vendored at `idta-specs:openapi/aas-specs-api-v3.1.2_Entire-API-Collection_V3.1.yaml`
(git blob 383f5c5c…4383, sha256 829b1ec5…60cc4): 135 paths, 224 operations, 15 tags,
with exactly the per-service counts of §1. The prose spec is vendored too:
`idta-specs:pdf/IDTA-01002-3-1-2_…pdf` (v3.1.2) and `idta-specs:pdf/IDTA-01002-3-2_…pdf` (v3.2,
current; §2a below).

---

## 1. The 15 service APIs

| Service | Endpoints | What it does |
|---|---|---|
| **Asset Administration Shell API** | 48 | CRUD on a SINGLE shell + its submodel refs + each submodel + each element (path-addressed) |
| **Asset Administration Shell Repository API** | 53 | Collection of shells. Same surface as the AAS API but prefixed with `/shells/{aasIdentifier}` |
| **Submodel API** | 36 | CRUD on a SINGLE submodel + its elements (path-addressed) |
| **Submodel Repository API** | 44 | Collection of submodels. Same surface as Submodel API but prefixed with `/submodels/{submodelIdentifier}` |
| **Asset Administration Shell Registry API** | 11 | Descriptor records: where to FIND a shell (the descriptor has endpoints/URLs, not the shell content itself) |
| **Submodel Registry API** | 6 | Descriptor records for submodels |
| **AAS Basic Discovery API** | 5 | Find a shell by its asset's `specificAssetId` (the supply-chain query path) |
| **AASX File Server API** | 5 | Server-side .aasx package storage |
| **Concept Description Repository API** | 6 | CRUD on ConceptDescriptions (the semantic catalogue) |
| **Description API** | 1 | Server self-description (capabilities, profiles supported) |
| **Serialization API** | 1 | Bulk export of shells + submodels as AASX / JSON / XML |
| **Async Bulk AAS Registry API** | 3 | Submit many descriptor registrations in one batch (async) |
| **Async Bulk Submodel Registry API** | 3 | Same for submodel descriptors |
| **Async Bulk Status API** | 1 | Poll the status of a bulk job |
| **Async Bulk Result API** | 1 | Fetch results of a finished bulk job |

The mental model is **two-tier**:
1. **Registry** = phonebook. Holds DESCRIPTORS (id + endpoint URLs).
   Lightweight, central. Tells you where to look.
2. **Repository** = the data. Holds the ACTUAL shells and submodels.
   Heavy, distributed. Repositories typically register themselves in a
   registry so consumers can find them.

A real deployment runs a Registry (centralised, EU-level in the DPP
story) and operators run their own Repositories that the Registry points
at.

**Discovery** sits next to the Registry: it answers "given an asset's
`specificAssetId` (e.g. its GTIN+serial), what is its globalAssetId / which
shells reference it?". The supply-chain query primitive.

---

## 2. The $-modifier pattern (content negotiation)

Every resource that returns a submodel or submodel element supports four
representations selected via a suffix on the URL:

| Suffix | Returns | Use when |
|---|---|---|
| (none) | Full metamodel JSON/XML serialisation | You want the entire model, including `semanticId`, `kind`, `qualifier`, etc. |
| `/$metadata` | Just the metadata attributes (no `value` payload) | Catalogue browsing, building a tree view, fast list views |
| `/$value` | Just the values (compact, no metamodel scaffolding) | Live runtime data binding, integration with REST consumers that don't need AAS semantics |
| `/$reference` | A `Reference` object pointing at the resource | Cross-references between submodels / shells |
| `/$path` | The list of fully-qualified `idShortPath`s within the submodel | Discovering what's INSIDE a submodel without fetching values |

**Examples** (from `/submodel`):
```
GET /submodel                          → full Submodel JSON
GET /submodel/$metadata                → Submodel without elements' values
GET /submodel/$value                   → { idShortA: 12, idShortB: "ABC", ... }
GET /submodel/$reference               → Reference shape
GET /submodel/$path                    → ["Nameplate.ManufacturerName", ...]
```

**The pattern composes** with the path:
```
GET /submodel/submodel-elements/Nameplate.ManufacturerName/$value
   → "ACME Industries"
GET /submodel/submodel-elements/Nameplate.ManufacturerName/$metadata
   → { idShort, modelType, semanticId, ... } (no value)
```

PATCH supports `/$value` and `/$metadata` too, so you can update either
the data or the catalogue scaffolding without rewriting the whole element.

**Normative basis** (Part 2 v3.1.2 p.128, Design Decisions): *"The SerializationModifier
"Content" changes the type the of payload for inputs or results. To ensure type-safe APIs,
this parameter is mapped to the path suffixes "/$value", "/$metadata", "/$reference", and
"/$path". Content="Normal" is mapped to the path without any "/$<content>" suffix."* Payload
size modifiers are query parameters instead (*"?level="* or *"?extent="*), and *"By default,
blobs are not part of the payload. Using ?extent=WithBLOBValue includes blobs"*. The same
clause: *"An endpoint of the HTTP/REST API shall always use HTTPS (Port 443)"*.

### 2a. `/$signed` (Part 2 v3.2 only)

Part 2 v3.2 (p.77, "Signatures") adds *"new endpoints /$signed for AAS, Submodel and
ConceptDescription, which provide a plain text JWS"* (`GetSubmodelByIdSigned GET
/submodels/{submodelIdentifier}/$signed`, likewise for shells and concept descriptions).
*"AAS signatures include the AAS JSON content as embedded payload in the JWS"*; header
`alg` (*"Currently only RS256 is used."*), `typ` (*"Currently only JWS is used."*), `x5c`
(*"The related root certificate must be exchanged by the business partners by an
additional secure channel."*), `sigT` (signature timestamp) and `sid` (GUID). Not in
v3.1.2: the v3.1.2 PDF has no `$signed` and no JWS.

---

## 3. Endpoint catalogue (verbatim from official OpenAPI)

Source: `github.com/admin-shell-io/aas-specs-api` →
`Entire-API-Collection/V3.1.yaml`. Service prefixes for Repository APIs
add a wrapper segment (e.g. `/shells/{aasIdentifier}` before everything
under "Asset Administration Shell API"). The tables below list the
sub-path; prepend the wrapper at deployment time.

### 3.1 Asset Administration Shell Repository API

The collection wrapper around the AAS API. Prepend `/shells/{aasIdentifier}`
to any AAS API path to address a specific shell.

Collection-level endpoints (top of `/shells`):

| Method | Path | Summary |
|---|---|---|
| GET | `/shells` | List shells (paginated, filterable by assetIds + idShort) |
| POST | `/shells` | Create a new shell |
| GET | `/shells/$reference` | List as References |
| GET | `/shells/{aasIdentifier}` | Get one shell |
| PUT | `/shells/{aasIdentifier}` | Create or update (full replace) |
| DELETE | `/shells/{aasIdentifier}` | Delete a shell |

Then every path under "Asset Administration Shell API" below (the
single-shell surface) lives under `/shells/{aasIdentifier}/...`. 53
endpoints in total.

### 3.2 Asset Administration Shell API (48 endpoints)

| Method | Path (relative to `/aas` or `/shells/{aasIdentifier}`) | Summary |
|---|---|---|
| GET | `/` | Get the shell |
| PUT | `/` | Update the shell (full replace) |
| GET | `/$reference` | Get as Reference |
| GET | `/asset-information` | Get the AssetInformation |
| PUT | `/asset-information` | Update AssetInformation |
| GET / PUT / DELETE | `/asset-information/thumbnail` | Manage the asset's thumbnail (binary file) |
| GET | `/submodel-refs` | List submodel references on this shell |
| POST | `/submodel-refs` | Add a submodel reference |
| DELETE | `/submodel-refs/{submodelIdentifier}` | Remove a submodel reference (does NOT delete the submodel) |
| GET / PUT / PATCH / DELETE | `/submodels/{submodelIdentifier}` | CRUD on a submodel via this shell |
| GET | `/submodels/{submodelIdentifier}/$metadata\|$value\|$reference\|$path` | $-modifier representations of the submodel |
| PATCH | `/submodels/{submodelIdentifier}/$metadata\|$value` | Patch metadata or values only |
| GET / POST | `/submodels/{submodelIdentifier}/submodel-elements` | List or create elements at the root |
| GET | `/submodels/{submodelIdentifier}/submodel-elements/$metadata\|$value\|$reference\|$path` | Bulk $-modifier views |
| GET / POST / PUT / PATCH / DELETE | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}` | CRUD on a specific element (`idShortPath` is dot-separated for nested SMCs, `idShortA.idShortB` etc.) |
| GET / PATCH | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/$metadata\|$value` | $-modifier on a single element |
| GET / PUT / DELETE | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/attachment` | File element binary content |
| POST | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/invoke` | Synchronously invoke an Operation |
| POST | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/invoke/$value` | Invoke (returns ValueOnly) |
| POST | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/invoke-async` | Async invoke (returns 202 + handleId) |
| GET | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/operation-status/{handleId}` | Poll async Operation status |
| GET | `/submodels/{submodelIdentifier}/submodel-elements/{idShortPath}/operation-results/{handleId}` | Fetch async Operation result |

### 3.3 Submodel Repository API (44) + Submodel API (36)

Mirrors the AAS Repository + AAS API structure, but for submodels in
isolation (not attached to a shell). The Submodel Repository wrapper is
`/submodels/{submodelIdentifier}`; the Submodel API surface is what's under
that.

Collection endpoints at `/submodels`:

| Method | Path | Summary |
|---|---|---|
| GET | `/submodels` | List submodels (paginated, filterable by `semanticId` + `idShort`) |
| POST | `/submodels` | Create a submodel |
| GET | `/submodels/$reference\|$metadata\|$value\|$path` | Bulk $-modifier views over the collection |
| GET / PUT / PATCH / DELETE | `/submodels/{submodelIdentifier}` | CRUD on one submodel |

The per-submodel surface is identical to the
`/aas/submodels/{submodelIdentifier}/...` paths from §3.2 (same
$-modifier + element + attachment + invoke + async patterns).

### 3.4 AAS Registry API (11)

The descriptor records. A descriptor is `(id, idShort, assetInformation,
endpoints[])` — it tells you where to fetch the shell, not what it
contains.

| Method | Path | Summary |
|---|---|---|
| GET | `/shell-descriptors` | List shell descriptors (filterable) |
| POST | `/shell-descriptors` | Register a shell descriptor |
| GET | `/shell-descriptors/{aasIdentifier}` | Get one descriptor |
| PUT | `/shell-descriptors/{aasIdentifier}` | Update |
| DELETE | `/shell-descriptors/{aasIdentifier}` | Unregister |
| GET | `/shell-descriptors/{aasIdentifier}/submodel-descriptors` | List the shell's submodel descriptors |
| POST | `/shell-descriptors/{aasIdentifier}/submodel-descriptors` | Attach a submodel descriptor |
| GET | `/shell-descriptors/{aasIdentifier}/submodel-descriptors/{submodelIdentifier}` | Get one submodel descriptor |
| PUT | `/shell-descriptors/{aasIdentifier}/submodel-descriptors/{submodelIdentifier}` | Update |
| DELETE | `/shell-descriptors/{aasIdentifier}/submodel-descriptors/{submodelIdentifier}` | Detach a submodel descriptor |
| GET | `/description` | Service self-description |

### 3.5 Submodel Registry API (6)

Same shape as AAS Registry but for stand-alone submodel descriptors.

| Method | Path | Summary |
|---|---|---|
| GET | `/submodel-descriptors` | List |
| POST | `/submodel-descriptors` | Register |
| GET / PUT / DELETE | `/submodel-descriptors/{submodelIdentifier}` | CRUD on one descriptor |
| GET | `/description` | Service self-description |

### 3.6 AAS Basic Discovery API (5)

Supply-chain query: given an asset's `specificAssetId` (e.g. its GTIN +
serial), what AAS shells reference it?

| Method | Path | Summary |
|---|---|---|
| GET | `/lookup/shells` | Returns a list of Asset Administration Shell IDs linked to the specific Asset identifier(s) |
| GET | `/lookup/shells/{aasIdentifier}` | Returns a list of Asset identifier key-value-pairs based on an Asset Administration Shell id |
| POST | `/lookup/shells/{aasIdentifier}` | Creates new Asset identifier key-value-pairs linked to an Asset Administration Shell |
| DELETE | `/lookup/shells/{aasIdentifier}` | Deletes all Asset identifier key-value-pairs linked to an Asset Administration Shell |
| GET | `/description` | Service self-description |

### 3.7 AASX File Server API (5)

Server-side storage for .aasx package files. Useful for environments
where consumers want the package binary, not the unpacked JSON.

| Method | Path | Summary |
|---|---|---|
| GET | `/packages` | List packages |
| POST | `/packages` | Upload an .aasx |
| GET | `/packages/{packageId}` | Download the .aasx |
| PUT | `/packages/{packageId}` | Replace |
| DELETE | `/packages/{packageId}` | Delete |

### 3.8 Concept Description Repository API (6)

The semantic catalogue.

| Method | Path | Summary |
|---|---|---|
| GET | `/concept-descriptions` | List (filterable by `isCaseOf` semanticId) |
| POST | `/concept-descriptions` | Create |
| GET / PUT / DELETE | `/concept-descriptions/{cdIdentifier}` | CRUD on one CD |
| GET | `/description` | Service self-description |

### 3.9 Description / Serialization / Bulk (small services)

| Service | Method/Path | Summary |
|---|---|---|
| Description | GET `/description` | Server capabilities, profile list (which subsets of the spec the server implements) |
| Serialization | GET `/serialization` | Bulk export of all shells + submodels as a single AASX/JSON/XML payload |
| Bulk AAS Registry | POST `/bulk/shell-descriptors` | Submit many shell registrations (returns 202 + handle) |
| Bulk AAS Registry | DELETE `/bulk/shell-descriptors` | Bulk unregister |
| Bulk Submodel Registry | POST/DELETE `/bulk/submodel-descriptors` | Same for submodel descriptors |
| Bulk Status | GET `/bulk/status/{handleId}` | Poll bulk job |
| Bulk Result | GET `/bulk/result/{handleId}` | Fetch bulk results |

---

## 4. Identifiers + Base64URL encoding

Every identifier in a path (`aasIdentifier`, `submodelIdentifier`,
`cdIdentifier`) is the URN/URL **encoded as Base64URL** (RFC 4648 §5,
URL-safe, no padding).

Encoding rule:
1. Take the raw `id` (e.g., `urn:battery:byd-hvs:SN12345`).
2. UTF-8 encode.
3. Base64URL-encode (use `-` and `_` instead of `+` and `/`, strip `=` padding).

```
urn:battery:byd-hvs:SN12345
  → dXJuOmJhdHRlcnk6YnlkLWh2czpTTjEyMzQ1
```

Example URL:
```
GET /shells/dXJuOmJhdHRlcnk6YnlkLWh2czpTTjEyMzQ1
```

**Why**: identifiers contain colons, slashes, and other reserved URL
characters. Base64URL is the spec's chosen way to make them URL-safe
without ambiguity.

`idShortPath` (used in element addressing) is the dot-separated path of
`idShort`s, NOT Base64-encoded:
```
GET /submodel/submodel-elements/Nameplate.ManufacturerName/$value
```

The two encodings coexist by position: identifiers in `{...Identifier}`
slots are Base64URL; `{idShortPath}` slots are dot-paths, URL-encoded.

Source (Part 2 v3.1.2 p.128): *"base64url-encoded values shall not contain or end with
the = character (so-called 'padding') to keep them URL-safe. An appropriate base64url
implementation needs to be used for encoding/decoding. See RFC 4648 for further
details."* and *"the UTF-8 decoded byte array representation of that string is used for the
base64url or base64-encoding."* For idShortPaths: *""." or "[index]" is used as a delimiter
in the idShortPaths. … Since an idShortPath could include square brackets like "[index]",
the idShortPath must be URL-encoded."* List items are addressed by index, e.g.
`sme1.sme2[0].p1`.

---

## 5. Pagination (Cursor pattern)

List endpoints (e.g., `GET /shells`, `GET /submodels`) use cursor-based
pagination. Request:

```
GET /shells?limit=20&cursor=eyJpZCI6InVybjpiYXR0ZXJ5OmEifQ==
```

Response wraps the result with `paging_metadata`:

```json
{
  "paging_metadata": { "cursor": "eyJpZCI6InVybjpiYXR0ZXJ5OmIifQ==" },
  "result": [
    { "id": "urn:battery:c", "idShort": "BatteryC", ... },
    ...
  ]
}
```

When the response's `cursor` is absent or empty, you've reached the end.
The cursor is opaque (don't decode it / depend on its shape); just round-
trip it.

`limit` is server-defined (typically max 100); send your preferred value
within the spec's documented range.

---

## 6. Error response shape (Result + messages)

Every failure response shape (4xx, 5xx) follows the `Result` shape:

```json
{
  "messages": [
    {
      "code": "404",
      "messageType": "Error",
      "text": "Submodel not found",
      "timestamp": "2026-05-31T12:00:00Z",
      "correlationId": "req-abc-123"
    }
  ]
}
```

- `messageType` ∈ `{Info, Warning, Error, Exception}` (Part 2 v3.1.2 p.120, `MessageTypeEnum`).
  `messageType` and `text` are mandatory; `code` (*"Technology-dependent status or error
  code"*, 1..32 chars), `correlationId` and `timestamp` are optional (p.119-120). Per §"Generic
  Status Codes" (p.118): *"Unsuccessful operations return one of the failure status codes and
  a result object"*; the success codes and `ServerNotImplemented` carry no result object. Often the same
  request returns multiple messages (e.g., one Error + several Warnings
  on a partial write).
- `correlationId` is the same value across server logs + downstream
  services for the same request — use it as your support handoff key.
- `code` is usually a stringified HTTP status, but vendors extend it
  with domain codes (e.g., `aasx.signature.invalid`).

**Common status codes:**
- `200 OK` — success with body
- `201 Created` — POST that created a new resource (with `Location` header)
- `202 Accepted` — async operation accepted (returns `handleId`)
- `204 No Content` — DELETE / successful PATCH without echo
- `400 Bad Request` — malformed body or path
- `401 Unauthorized` — missing or invalid auth (Bearer / mTLS)
- `403 Forbidden` — auth was valid but role lacks permission
- `404 Not Found` — identifier doesn't resolve
- `405 Method Not Allowed` — service supports the path but not the method (e.g., a read-only profile)
- `409 Conflict` — `POST` of an identifier that already exists; concurrent-update conflict
- `415 Unsupported Media Type` — not in the spec's generic status table (Table 6, p.118-119); a
  server may still send it when the body's Content-Type is wrong. (`application/asset-administration-shell-package+xml`
  is defined nowhere; see [[aasx-format]] §3.)
- `501 Not Implemented` — Table 6 `ServerNotImplemented`: *"Intended for cases where API
  Operations beyond the supported service profiles are requested."*
- `500 Internal Server Error` — server bug; correlationId is critical

---

## 7. Service profiles (what to implement)

The spec defines **profiles** — labelled subsets of the API that a server
declares support for via the `/description` endpoint. The most common
profiles in production:

The profiles are **numbered per service specification**, not named
(Part 2 v3.1.2 p.111, `ServiceSpecificationProfileEnum`; each exists for `/3/0/` and `/3/1/`):

| Service specification | SSP-001 | SSP-002 | SSP-003 |
|---|---|---|---|
| AssetAdministrationShellServiceSpecification | Full | Read | — |
| SubmodelServiceSpecification | Full | Value | Read |
| AasxFileServerServiceSpecification | Full | — | — |
| AssetAdministrationShellRegistryServiceSpecification | Full | Read | Bulk (3.1 only) |
| SubmodelRegistryServiceSpecification | Full | Read | Bulk (3.1 only) |
| DiscoveryServiceSpecification | Full | — | — |
| AssetAdministrationShellRepositoryServiceSpecification | Full | Read | — |
| SubmodelRepositoryServiceSpecification | Full | Read | Template |
| ConceptDescriptionRepositoryServiceSpecification | Read Template | — | — |

The identifier is `https://admin-shell.io/aas/API/3/1/<ServiceSpecification>/SSP-00n`
(literal text: *"Indicates that the server implemented all features of the Asset
Administration Shell Service Specification Read Profile in version 3.1."*). Names such as
"read-only" or "minimal" are informal; never put them in `/description`.

A consumer should call `GET /description` first to learn which profiles
the server supports, then only use endpoints within those profiles.

The `/description` response shape:

```json
{
  "profiles": [
    "https://admin-shell.io/aas/API/3/1/AssetAdministrationShellRepositoryServiceSpecification/SSP-001",
    "https://admin-shell.io/aas/API/3/1/SubmodelRepositoryServiceSpecification/SSP-002"
  ]
}
```



---

## 8. Authentication

The spec is **auth-mechanism-agnostic** but recommends:
- **OAuth 2.0 / OIDC Bearer tokens** for end-user / service-account access
- **mTLS** for B2B service-to-service in DPP / Catena-X
- **API keys** as a deployment-specific simplification (NOT in the spec but
  common in commercial AAS repository deployments)

Token claims that drive access decisions (when OAuth is used):
- `scope` — string like `aas:read aas:write submodel:write`
- `aud` — the repository/registry's audience
- `iss` — the trusted IdP (Keycloak, Azure AD, custom)

Role mapping is repository-specific. Common pattern: anonymous → public
shells only; authenticated user → own org's shells; service account →
cross-org read for monitoring; admin → full.

For DPP and the four-tier access (consumer / verified / regulator /
recycler), see `dpp-knowledge` §5. The AAS API surface is the same; the
GATE is enforced upstream of the API (typically in an API gateway or in
a per-request authorisation hook).

---

## 9. Pitfalls and non-obvious rules

- **The Registry holds POINTERS.** It does NOT hold the shell content.
  A `GET /shell-descriptors/{id}` returns endpoints, not data. Resolve to
  the Repository to get the actual shell.
- **`/aas/submodels/{x}` vs `/submodels/{x}`.** The first is the
  submodel via the shell's lens (the shell must have a ref to it); the
  second is standalone. Same submodel can be reachable via both; the
  Repository is the source of truth.
- **Base64URL encoding the identifier is mandatory.** A raw `urn:foo`
  in the path won't route. Spec-compliant clients always encode.
- **`PUT` is full replace, `PATCH` is partial.** Common mistake: using
  PUT to update one field — you wipe everything else.
- **`PATCH /$value` vs `PATCH /$metadata` are DIFFERENT semantics.**
  $value patches just values; $metadata patches just structural metadata.
  Don't conflate.
- **`/invoke` returns synchronously, `/invoke-async` returns 202 +
  handleId.** Mixing them up leaves connections hung or polling endpoints
  that don't exist.
- **Operation status vs result are separate endpoints.** `operation-status`
  returns the lifecycle, `operation-results` the actual output. Poll status first,
  fetch the result on `Completed`. The `ExecutionState` literals (Part 2 v3.1.2 p.122)
  are `Initiated` (*"ready to be executed (initial state)"*), `Running`, `Completed`,
  `Canceled`, `Failed` and `Timeout` (*"timed out due to given client or server timeout"*).
- **`/description` is usually left unauthenticated** (deployment practice, not stated in
  IDTA-01002 v3.1.2; the spec defines it only as *"Provide additional information on interface
  endpoint; may also be used at a server endpoint to list all descriptions available on that
  server"*). Putting it behind auth breaks discoverability.
- **`Result.messages` can be multi-line.** Don't show only the first;
  multi-error responses (partial writes, validation reports) chain Errors
  + Warnings together.
- **Pagination cursors are opaque.** Don't try to decode them to skip
  pages — the cursor schema is vendor-defined within the spec.
- **`POST /shells` with an existing `id` is `409`, not silent overwrite.**
  Use `PUT /shells/{id}` for upsert.
- **`/$reference` ALWAYS returns a `Reference` (the AAS structure), not
  a URL.** People expect a string; surface the Reference.keys properly.
- **A `semanticId` on every submodel is not required by IDTA-01002.** (This skill
  claimed a 400 until 2026-10-28; no such rule is in Part 2 v3.1.2. Part 1 only
  recommends semanticIds.) Some servers enforce it; treat it as server policy.
- **Discovery's `specificAssetIds` query is repeated key-value pairs**,
  not a single object. The OpenAPI spec uses `style=deepObject` which not
  all client generators handle right; check your client.

---

## 10. Authoritative references

- **Spec (HTML)**: [industrialdigitaltwin.io/aas-specifications/IDTA-01002/v3.1.2/](https://industrialdigitaltwin.io/aas-specifications/IDTA-01002/v3.1.2/) — the rendered Part 2 specification.
- **Spec (official PDFs, vendored)**: `idta-specs:pdf/IDTA-01002-3-1-2_AAS-Specification_Part2_API.pdf`
  and `idta-specs:pdf/IDTA-01002-3-2_SpecificationAssetAdministrationShell_Part2_API.pdf`
  (industrialdigitaltwin.org content hub; sha256 in `VERSION.json`).
- **OpenAPI YAMLs** (the SOURCE OF TRUTH for endpoints):
  [github.com/admin-shell-io/aas-specs-api](https://github.com/admin-shell-io/aas-specs-api).
  Files of interest:
  - `Entire-API-Collection/V3.1.yaml` — everything in one file
  - `AssetAdministrationShellRepositoryServiceSpecification/openapi.yaml`
  - `SubmodelRepositoryServiceSpecification/openapi.yaml`
  - `AssetAdministrationShellRegistryServiceSpecification/openapi.yaml`
  - `DiscoveryServiceSpecification/openapi.yaml`
  - `AasxFileServerServiceSpecification/openapi.yaml`
  - `ConceptDescriptionRepositoryServiceSpecification/openapi.yaml`
- **SwaggerHub**: the same YAML rendered as interactive Swagger UI.
  Search "aas-specs-api" on swaggerhub.com.
- **Reference implementations**:
  - Eclipse BaSyx (Java) — `github.com/eclipse-basyx`
  - Eclipse FA³ST (Java) — `github.com/FraunhoferIOSB/FAAAST-Service`
  - Admin-Shell-io reference impl (Python) — `github.com/admin-shell-io/aas-core3.0-python`

---

## Behavioural notes for Claude using this skill

- When the user pastes an AAS URL, **decode the Base64URL identifier
  first** before guessing the resource. The URL won't be readable as-is.
- When recommending an endpoint, **always include the $-modifier the
  user actually wants**. "Get the submodel value" is `/$value`, not the
  bare submodel path.
- For Repository design, **lead with `/description`** — that's how
  clients discover what your server supports. A server without a working
  `/description` endpoint is functionally invisible.
- When asked about authentication, **separate the API surface from the
  auth mechanism**. The spec doesn't mandate one; recommend
  OAuth2/OIDC for human-facing, mTLS for B2B, API keys only for
  internal-tooling simplicity.
- For supply-chain / DPP queries (find shells by asset id), **lead with
  Discovery (§3.6)**, not Repository search. Discovery is the spec-
  blessed primitive for that.
- Cite the OpenAPI YAML on github (not the rendered PDF) as the
  source of truth for endpoint shape. The YAML is what implementations
  generate from.
