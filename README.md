# mario-contra-updates

Release channel + update verification for the **mario-contra** NES project.
This repo owns *the truth about versions*: which build is current on which
channel, what its hashes are, and whether a downloaded ROM is authentic.

Everything is generated and validated in GitHub Actions; the checked-in
`manifest.json` is the published contract that clients (the Windows/Linux/Android
packagers and the backend) consume.

## Model

```
manifest.json                     stable channel, current release, hashes, ROM contract
channels/<name>.json              per-channel pointer: stable, beta, nightly
releases/<version>.json           immutable record per published version
schema/manifest.schema.json       JSON-schema the manifest must satisfy
CHANGELOG.md                      human readable release notes
```

`tools/updates/build_manifest.py` reads the core repo (latest release / latest
successful `build-rom` run), downloads the ROM, re-verifies the ROM contract,
and writes `manifest.json` + `releases/<version>.json`.
`tools/updates/verify_update.py` is the client-side verifier: given a ROM file
and a manifest it answers “is this build authentic and current?”.

## CI

`.github/workflows/updates-sync.yml`
* runs on a schedule, on `repository_dispatch` (`core-rom-released`) and on demand
* syncs the manifest from the core repo, validates it against the schema,
  commits the result and (on tags) publishes a release note.

`.github/workflows/updates-verify.yml`
* re-downloads every referenced artefact and proves the hashes still match
  (catches a tampered or re-uploaded asset).
