# KeyTune plugins

Public community catalog for the KeyTune marketplace. The legacy Windows client reads `catalog.json` from the `main` branch. That feed stays on API 2. A separate `catalog-v3.json` feed is reserved for clients that understand API 3 and the compatibility profile, and starts empty. A newer client must not fall back to the legacy feed when the new one is missing.

## Install

In KeyTune's plugin manager, choose **Open marketplace**, select a plugin, and review its details and permissions before confirming. You can also download a `.ktplugin` release asset and install it through the manager.

Plugins are Python code with access to your computer. Install only plugins from authors you trust. A separate process isolates ordinary failures but is not a security sandbox.

## Contribute

1. Create a plugin following the developer guide: [English](https://github.com/Ed-Fe/KeyTune/blob/main/docs/plugins.en.md), [Português](https://github.com/Ed-Fe/KeyTune/blob/main/docs/plugins.md), or [Español](https://github.com/Ed-Fe/KeyTune/blob/main/docs/plugins.es.md).
2. Publish the `.ktplugin` package in a public release of your repository.
3. Calculate the final file's SHA-256; in PowerShell: `Get-FileHash file.ktplugin -Algorithm SHA256`.
4. Open a pull request adding or updating an entry in `catalog.json`: ID, name, version, description, author, homepage, HTTPS package URL, lowercase SHA-256, and `verified: false`.
5. Include the compatibility profile: `runtime` (`python` or `javascript`), `platforms`
   (`windows`, `android`, or both), `api_version`, and `minimum_keytune_version`.
   Python is Windows-only. All four fields must match the package; older entries
   without a profile are treated as Windows-only Python.
6. Wait for automated validation and maintainer review.

Publish a new version whenever a package changes. Do not replace already cataloged assets. Each ID appears once in the catalog, pointing to the currently distributed version.

The `verified` field is reserved for maintainers after human review of provenance; it does not guarantee security. Automation checks the schema, unique IDs, download, checksum, ZIP paths, manifest, entrypoint, and compatibility with the reference KeyTune version. It does not execute the plugin.

## Maintenance

The catalog describes compatibility; it does not enable a runtime on either platform.
The pinned KeyTune validator must already understand a package format before it can
be published here. Do not mark a preview runtime as supported, replace existing
release assets, or change the pinned validator to an unreviewed branch.

The workflow pins KeyTune's code to a reviewed commit. Update that reference when the supported contract changes. Workflow and validator changes also require maintainer review.

To validate locally, install `jsonschema` and run `python scripts/validate_catalog.py --keytune ../Media-Player`. This downloads packages and installs them only in temporary directories, without activation.

### Marketplace portátil (API 3)

O `catalog-v3.json` é a fonte pública de plugins JavaScript portáteis. O
`catalog.json` continua sendo o catálogo legado de plugins Python para Windows.
Uma lista vazia significa que ainda não há pacotes portáteis publicados.

Os apps baixam pacotes exclusivamente deste repositório, por URL de release ou
pelo caminho `packages/` em um commit completo e imutável. Pacotes e entradas são
revisados separadamente do app. A instalação não executa o código. Confira a
compatibilidade e as permissões no KeyTune antes de abrir um plugin.

To check a candidate locally, put its already acquired `<id>-<version>.ktplugin`
next to other candidate artifacts, and keep a separate candidate catalog and
provenance ledger. Use a trusted API 3 KeyTune checkout, not plugin source:

```sh
python scripts/validate_portable.py --keytune ../KeyTune --catalog ./candidate.json \
  --artifacts ./artifacts --provenance ./candidate-provenance.json
```

The ledger is a separate marketplace review input, not a field sent to apps.
For each candidate ID, an independently reviewed record lists `repository`
(`owner/repo`), `tag`, the full 40-character `source_commit`, `asset` and
lowercase `sha256` under `{"schema_version": 1, "artifacts": { ... }}`.
Reviewers verify the release/tag-to-commit relationship and that the artifact
was built from that reviewed source before accepting a record. The offline
gate checks that this review record's GitHub release asset URL and SHA-256
match the catalog and the local bytes. For a pinned raw URL use the same
`source_commit` in the URL, use an empty `tag`, and put the archive in `packages/`. This check
neither contacts GitHub nor verifies
a signature, attestation, or the remote tag by itself. Such matching does not
make a plugin safe or eligible to activate.

The current portable runner accepts one UTF-8 JavaScript module only, so this
gate requires the root `keytune-plugin.json` and its declared `.mjs` entrypoint
with no other files. It checks bounded archive/member/manifest/module sizes,
safe ZIP names, duplicate JSON keys and paths, exact catalog/manifest metadata,
sandbox declaration, and compatibility with the pinned API contract. It never
extracts or runs a plugin. Additional files and supported host capabilities can
be revisited only with corresponding app contract and test updates.
