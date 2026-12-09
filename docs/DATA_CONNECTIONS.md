# Data connections (bring your own credentials)

Plan 5b of `COMPETITIVE_STRATEGY_PLAN.md`. A firm connects a data subscription it already pays
for; Quorum fetches with the firm's own credentials and treats the result as that firm's
licensed data. No vendor ships yet: the only registered source is the labeled demo
`mock_vendor`.

## Flow

```
Settings -> Data sources  --PUT /api/v1/data-connections/{vendor}-->  DataConnectionService.connect
    validate fields -> source.test_connection() -> envelope-encrypt -> org_data_connections (+ audit log)

ingest run (worker)  -> IngestionService -> DataConnectionService.resolve_credentials (decrypt, in memory)
    -> orchestrator.fetch_ticker(org_id=..., credentials=...) -> CredentialedSource.fetch_with_credentials
    -> evidence (source_type = vendor key, metadata.vendor / licensed) -> connection last_success_at / status
```

Routes (admin role only): `GET /vendors`, `GET /`, `PUT /{vendor}`, `POST /{vendor}/test`,
`DELETE /{vendor}`. Responses carry masked hints (`••••abcd`) only. Credentials are write-only.

## Storage and encryption

Table `org_data_connections` (migration `016`): one row per `(org_id, vendor)`, RLS in the same
migration. `quorum/infra/secrets_crypto.py` does envelope encryption: a random data key per
credential (AES-256-GCM), wrapped under the master key `DATA_CONNECTION_KEY`. Both layers bind
`org_id|vendor` as AAD, so a blob copied to another org's row fails to decrypt. `key_version` is
stored in the row.

- **Fail closed:** no/invalid key means connect, test and decrypt return 503 / skip; production
  boot rejects a malformed key. There is no generated fallback key; tests use a fixture.
- **Rotation:** set a new `DATA_CONNECTION_KEY`, bump `DATA_CONNECTION_KEY_VERSION`, list old keys
  in `DATA_CONNECTION_PREVIOUS_KEYS` (`1:<key>,2:<key>`), run
  `DataConnectionService.rewrap_stale(session, org_id)` per org, then drop the old keys.
  (No scheduled job yet; see Not built.)
- **Never logged or returned:** plaintext and key material stay out of logs, exceptions, audit
  metadata and API responses. Credentialed fetch errors are stored as fixed codes
  (`vendor_auth_failed`, `fetch_failed`, ...), never raw exception text.

## Adding a vendor

Subclass `CredentialedSource` (`quorum/ingestion/credentialed.py`): set `source_type` (the vendor
key), `display_name`, `credential_fields`, implement `test_connection()` and
`fetch_with_credentials()`, call `self.label_result(...)`, and register it in
`quorum/ingestion/registry.py`. Do this only after the vendor-terms checklist below passes.

## Licensed data is per-org (plan 5.2 rule 1)

- Cache keys for credentialed sources include the org (`ingestion:org-<id>:<source>:...`). Public
  sources keep the shared key format. A credentialed source with no org or credentials is never
  fetched (`vendor_not_connected`) and nothing is cached for it.
- Rate-limit buckets are per org (`org-<id>:<source>`), sized by `rate_limit_per_minute`.
- Evidence keeps the vendor as `source_type`, which is what the run data-quality labels
  (migration 010) group on. Items also carry `metadata.vendor`, `licensed`, `redistributable`.
- `quorum/services/licensed_evidence.py` is the single hook that sets `evidence.license` and
  `evidence.redistributable` once those columns exist (plan 5.2 rule 2; no-op until then).
- Test: `tests/test_data_connections.py::test_licensed_cache_never_crosses_orgs`.

## Demo vendor

`mock_vendor` returns synthetic items labeled `stub` and is registered only when
`QUORUM_MOCK_VENDOR=1` and `APP_ENV != production` (production boot fails if the flag is set).
It accepts any API key starting with `mock-valid`.

## Vendor-terms checklist (plan 5.2 rule 3, gate before building any connector)

1. Written confirmation (or partner agreement) that customer-credential access by a third-party
   application is allowed.
2. Written confirmation that feeding content to third-party AI/LLMs and producing derived works
   (theses, summaries) is allowed.
3. Redistribution: may licensed spans appear in shared reports and PDFs? If not, set
   `redistributable = False` so shares show the citation only.
4. Storage and retention: may we persist spans as evidence, embed them, and keep them after the
   subscription ends? Define the deletion path on disconnect.
5. Rate limits and quotas per customer key; set `rate_limit_per_minute` accordingly.
6. Auth model: static API key vs OAuth; scopes to request; how revocation is detected.
7. Attribution and display requirements; audit rights the vendor may claim.
8. Legal review recorded alongside the connector before it is enabled in production.

## Not built yet

- Run planning does not add connected vendors automatically: a run must list the vendor in its
  `sources` (the ingestion API accepts `mock_vendor`).
- Disconnect deletes the credential row but not previously stored evidence.
- Shared-report redaction (plan 5.2 rule 2) and scheduled key rotation.
