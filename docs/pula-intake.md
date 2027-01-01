# Pula (Mavuno) farmer intake: message contract

This is what the Farmer Registry accepts from the Pula integration
(`oan_pula_integration_gen2`) for a **new farmer**, and what it does with it.
An update to a farmer (one section per message, with `section` and `sections`) goes to the
same endpoint and is done at once (`pula/ingest.py`). A farmer still on a draft or pending form
(named by `pula_id` or a national ID) is updated on the form. A registered farmer (named by
`functional_record_id`) gets one change request of the section's rows, created by Pula
Integration and approved as the section's approval policy says. Its id is the answer's
correlation id. A phone or land the farmer already has (matched by phone number or land id) is
changed, and any other is added.

| | |
|---|---|
| Endpoint | `POST {partner-api}/partner/ingest_data?data_model=PULA_TO_FARMER_INTAKE` |
| Sender | `pula-partner`, an active partner in Partner Management with an RS256 key |
| One message | One farmer |
| Seed | the `pula_to_farmer_intake*` rows in `farmer-extension/.../meta_data/`: `data-models/data_models.sql`, `registry-inbound-message-rules/incoming_model_key_paths.sql`, `incoming_model_semantic_patterns.sql`, `incoming_templates.sql`, `register-metadata/g2p_registry_documents.sql` |
| Registry code | `external_integrations/pula/` and `ingestion_pipeline/` of `farmer-extension/src/openg2p_registry_farmer_extension/` |

## 1. The envelope

```json
{
  "signature": "<RS256 JWT, see below>",
  "header": {
    "message_id": "pula:ET-1:head:0:3f2a9c1b7d4e:118",
    "sender_id": "pula-partner",
    "signature_algorithm": "RS256"
  },
  "message": {
    "search_response": [{
      "data": {"reg_type": "Farmer", "reg_record_type": "Farmer", "reg_records": [ <the record> ]}
    }]
  }
}
```

Only `search_response[0].data.reg_records[0]` is read. Extra responses or records are ignored.

### Signing

`signature` is a JWT, signed RS256 with the private key whose public half Partner Management holds for
`pula-partner`:

| Part | Value |
|---|---|
| Header `alg` | `RS256` |
| Header `kid` | The key id registered in Partner Management |
| Claim `iss` | `pula-partner` (equal to `header.sender_id`) |
| Claim `iat`, `exp` | Signing time and expiry; `exp - iat` is at most 300 seconds |
| Claim `message_id` | Equal to `header.message_id` |
| Claim `body_sha256` | Hex SHA-256 of `message`, serialized with sorted keys and no spaces: `json.dumps(message, sort_keys=True, separators=(",", ":"), allow_nan=False)` |

`header.signature_algorithm` must be `RS256`. A plain DCI header without it is refused. The registry
fetches the key from Partner Management by partner and `kid`, and only an active partner's current key
is served (`ingestion_pipeline/signature.py`).

### Message ids

The registry accepts each `message_id` once per partner (`ingestion_pipeline/signed_ingest.py`):

* **The same id with the same `message`** gets the first message's correlation id back, and nothing is
  ingested twice. Retrying after a lost answer is therefore safe.
* **The same id with a different `message`** is refused with `REQ-VAL-000`. A changed farmer needs a new
  message id.

## 2. The record

The registry reads `sections` and `head_household_id`. Any other top-level key is ignored, including the
`pula_id` the integration also sends there: the farmer's id is the one on the identity row.

```json
{
  "head_household_id": "<only for a member of a registered head's household>",
  "sections": {
    "farmer_household_lookup": [{"is_household_head": true}],
    "farmer_identity": [{"import_source": "PULA", "pula_id": "ET-1", "consent_form": true,
                         "foundational_id": "...", "enumerator_name": "...", "data_collection_date": "2026-12-01"}],
    "farmer_personal_details": [{"first_name": "...", "gender": "Male", "...": "..."}],
    "farmer_lands": [{"land_ref": "land-1", "land_id": "...", "certificate_storage_id": {"__type": "File", "...": "..."}}],
    "farmer_crops_intake": [{"link_land_ref": "land-1", "commodity": "CROP_MAIZE"}]
  }
}
```

### Sections

`sections` maps section names to lists of rows (objects). Only the Farmer Ingestion Intake form's sections are
accepted: `farmer_household_lookup`, `farmer_identity`, `farmer_personal_details`, `farmer_photo`,
`farmer_phones`, `farmer_email`, `farmer_socio_economic_health`, `household_information`, `hh_members`,
`farmer_location`, `farmer_lands`, `farmer_crops_intake`, `farmer_farm_inputs_intake`,
`farmer_livestock_intake`, `farmer_membership` and `farmer_documents`. Any other name refuses the message.

| Rule | |
|---|---|
| `farmer_identity[0].import_source` | `PULA` |
| `farmer_identity[0].pula_id` | Required: the farmer's Mavuno farm id, at most 64 characters |
| Rows per section | At most 100; at most 20 lands |
| Field names and values | The intake form's own fields, holding the registry's own Master Data codes (ETH-OAN pack). The registry maps no codes: the integration's crosswalk does |
| Set by the registry only | `internal_record_id`, `link_internal_record_id`, `oan_documents` and `matched_household_id` are removed from every row |

### Lands and what grows on them

Each land carries its own `land_ref`, a short text unique within the message. Crop, farm input and livestock
rows name their land with `link_land_ref`. The registry gives each land a new id and refuses a child row whose
`link_land_ref` names no land of this farmer. Both refs are removed before the intake is saved.

### Household

* **A household head, or a farmer with no registered head:** send `household_information` and `hh_members`
  (the roster). Its counts must match the rows.
* **A member of a household whose head is already registered:** send `head_household_id`, the household's id
  (the head's `link_internal_record_id`), and no `household_information` or `hh_members`. The id must belong to
  exactly one active registered household head whose `import_source` is `PULA`.

### Files

A file goes inline, in the field that holds its document id:

```json
{"__type": "File", "name": "farmer.jpg", "type": "image/jpeg", "data": "<base64>"}
```

The registry checks and stores each file as a registry document created by "Pula Integration", and puts the
document's id in the field. Fields that take a file are the farmer's photo
(`farmer_photo.record_image_document_id`) and a land's certificate (`farmer_lands.certificate_storage_id`). A
document id the registry already holds may be sent instead of the file. Pula sends no identity document, and
section-level document attachments are not part of this contract.

## 3. One farmer, sent once

A new farmer is refused when the registry already has its `pula_id` (`pula/known_farmer.py`):

| The `pula_id` is on | Refused as |
|---|---|
| A registered farmer that is not archived | `pula_id ET-1 is already registered as farmer <record id>` |
| An intake still in hand: a draft, in approval, or approved and not yet in the register | `... is already on intake <application reference>` |
| An earlier Pula message already enriched and not yet made into an intake | `... is already in message <ingest id>, on its way to an intake` |

A rejected or cancelled intake does not hold the id, so the farmer may be sent again. Messages for the same
`pula_id` are checked one at a time, so two sent together cannot both pass. A change to a farmer the registry
already has goes through the update path, never as a second new farmer.

## 4. What the registry answers

The Partner API answers HTTP 200 with the DCI commons response:

* **Accepted:** the message's `correlation_id`. The integration then follows the message in the registry.
* **Refused** (an error code): a `REQ-...` code is a fault in the request and is final. Any other code is the
  deployment's, and the message can be retried unchanged.
* **HTTP 401:** the signature was refused (unsigned, tampered, expired, an unknown key, or an inactive partner).

Everything after acceptance happens in the registry's worker. A message refused there (one of the rules in §2
or §3) is marked failed, and its reason is the failed stage's `*_latest_error_code` in `incoming_classified_data`.
The integration reads this by partner and message id.

## 5. After acceptance

1. The worker classifies the message onto the Farmer register and the Farmer Ingestion Intake form.
2. `G2PDciFarmerCreateEnricherService` applies §2 and §3, then:
   * looks the lands up in NRLAIS when `OAN_LAND_LOOKUP_ENABLED` is on (`nrlais/land_data_enrichment.py`), and
   * checks the Fayda ID with NIDP when `OAN_NIDP_LOOKUP_ENABLED` is on (`nidp/fayda_data_enrichment.py`),
   * and stores the files.
3. `pula_to_farmer_intake.j2` hands the sections to the worker, which saves the intake with "Pula Integration"
   as its creator (`ingestion_pipeline/actor.py`).
4. The worker submits the intake with its client-credentials token (`common/service_token.py`).
   An intake the form's rules refuse stays a **draft**, with the reasons in its remarks, for staff to complete
   and submit.
5. A submitted intake goes for approval. The approver rule in `awe_meta_data/60_pula_approver.sql` names
   `service-account-pula-approver` when `import_source` is `PULA`. Once the intake is approved, the farmer is
   written to the register.

## 6. Updates

The Partner API saves an update as it receives it, so the answer itself says when one is refused, and why.

* **Which farmer:** the one that `functional_record_id` names, or the one form that `pula_id`, `foundational_id`
  (the FAN), `fin` or `rid` names. Each id is matched with its own field; spaces in the national IDs, and dashes, are
  ignored. Ids that name two farmers are refused, and so is a `pula_id` other than the one the farmer has. A farmer
  on a form without a `pula_id` gets the one sent.
* **On a draft or pending form:** the values are written on the form's own rows, with no change request, as the form's
  approval covers them. The answer's correlation id is `intake-form:` and the form's submission id. A phone or
  land the form does not have is refused: add it on the form, or send it once the farmer is approved.
* **Fields:** the fields §2 removes from a new farmer's rows are removed here too. An update that sets another field
  the registry keeps (`pula_id`, `import_source`, `functional_record_id`, `record_status` and the like) is refused. A
  field the form has no column for is dropped, with a warning in the log.
* **Coded values** are checked against Master Data. When it cannot be read, the update fails with an error the sender
  can retry.
* **A changed FAN, FIN or RID** resets the Fayda status, and the worker asks NIDP again once the form is submitted
  (`nidp/recheck.py`).

## 7. Running it

* **Partner Management:** `pula-partner` is active, with the public key and `kid` the integration signs with.
* **Worker:** `REGISTRY_CELERY_WORKERS_AWE_{ENABLED,TOKEN_URL,CLIENT_ID,CLIENT_SECRET}` must be set, or
  intakes are finalized without starting approval.
* **Seed:** the `pula_to_farmer_intake*` seed rows are upserted on every seed run, so each deploy puts them back
  to what the file says. To stop Pula intakes, deactivate `pula-partner` in Partner Management; an edit to these
  rows does not survive the next deploy.
* **Tests:** `farmer-extension/tests/test_pula_*.py` and `test_signed_ingest.py`.
