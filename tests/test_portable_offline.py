import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile

from scripts.validate_portable import ValidationError, load_document, validate_feed, validate_provenance


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "example.archive"
ASSET = f"{PLUGIN}-1.0.0.ktplugin"
MOD = "main/provider.mjs"
URL = f"https://github.com/Ed-Fe/keytune-plugins/releases/download/v1.0.0/{ASSET}"
MANIFEST = {
    "id": PLUGIN, "name": "Public archive", "author": "Example", "version": "1.0.0",
    "entrypoint": MOD, "api_version": "3.0", "minimum_keytune_version": "2.6.0",
    "runtime": "javascript", "platforms": ["windows", "android"], "isolation": "sandbox",
    "permissions": ["media.source", "network"], "network_origins": ["https://archive.example"],
}
ENTRY = {key: MANIFEST[key] for key in
         ("id", "name", "author", "version", "api_version", "minimum_keytune_version", "runtime", "platforms")}
ENTRY["download_url"] = URL


class OfflineValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / ASSET

    def write(self, manifest=None, module=b"throw Error('Do not run this fixture');", extras=()):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            raw = MANIFEST if manifest is None else manifest
            archive.writestr("keytune-plugin.json", json.dumps(raw) if isinstance(raw, dict) else raw)
            archive.writestr("main/", "")
            archive.writestr(MOD, module)
            for filename, content in extras:
                archive.writestr(filename, content)

    def input_files(self, changes=None, provenance_changes=None):
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        entry = dict(ENTRY, sha256=digest)
        entry.update(changes or {})
        record = {"repository": "Ed-Fe/keytune-plugins", "tag": "v1.0.0",
                  "source_commit": "1" * 40, "asset": ASSET, "sha256": digest}
        record.update(provenance_changes or {})
        doc = {"schema_version": 1, "artifacts": {PLUGIN: record}}
        catalog, provenance = self.root / "feed.json", self.root / "provenance.json"
        catalog.write_text(json.dumps({"schema_version": 1, "plugins": [entry]}), encoding="utf8")
        provenance.write_text(json.dumps(doc), encoding="utf8")
        return catalog, provenance

    def command(self, *, changes=None, provenance_changes=None, hold=False):
        keytune = os.environ.get("KEYTUNE_PORTABLE_TEST_CHECKOUT")
        if not keytune:
            self.skipTest("Set KEYTUNE_PORTABLE_TEST_CHECKOUT to a trusted API 3 checkout")
        catalog, provenance = self.input_files(changes=changes, provenance_changes=provenance_changes)
        cmd = [sys.executable, str(ROOT / "scripts" / "validate_portable.py"), "--keytune", keytune,
               "--catalog", str(catalog), "--provenance", str(provenance), "--artifacts", str(self.root)]
        return subprocess.run(cmd + (["--hold-empty"] if hold else []), capture_output=True, text=True,
                              encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"), check=False)

    def fail_command(self, message, **kwargs):
        result = self.command(**kwargs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)

    def test_current_public_document_and_provenance_match(self):
        entries = validate_feed(load_document(ROOT / "catalog-v3.json"))
        records = validate_provenance(load_document(ROOT / "portable-provenance.json"), entries)
        self.assertEqual(set(records), {entry["id"] for entry in entries})

    def test_candidate_works_offline_without_executing_the_module(self):
        self.write()
        result = self.command()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK offline: example.archive 1.0.0", result.stdout)
        self.fail_command("público deve ficar vazio", hold=True)

    def test_provenance_rejects_mismatched_url_hash_and_unpinned_source(self):
        self.write()
        self.fail_command("diverge da procedência", changes={"download_url": "https://example.test/archive.ktplugin"})
        self.fail_command("diverge da procedência", provenance_changes={"source_commit": "main"})
        self.fail_command("diverge da procedência", provenance_changes={"asset": "/../" + ASSET})
        wrong_digest = "0" * 64
        self.fail_command("não corresponde ao pacote", changes={"sha256": wrong_digest},
                          provenance_changes={"sha256": wrong_digest})

    def test_bundle_rejects_paths_types_collisions_and_additional_modules(self):
        symlink = zipfile.ZipInfo("symbol")
        symlink.create_system = 3
        symlink.external_attr = 0o120777 << 16
        cases = [
            (("../file.js", "text"), "insegura"), (("main//other", "text"), "insegura"),
            (("CON.txt", "text"), "insegura"), ((symlink, "destination"), "insegura"),
            (("MAIN/provider.mjs", "duplicate"), "duplicados"),
            (("other.mjs", "unexpected"), "apenas o manifesto e o módulo"),
        ]
        for extra, expected in cases:
            with self.subTest(extra=extra):
                self.write(extras=[extra])
                self.fail_command(expected)

    def test_bounds_and_duplicate_manifest_keys(self):
        self.write(module=b"x" * (256 * 1024 + 1))
        self.fail_command("insegura")
        self.write(manifest=json.dumps(MANIFEST)[:-1] + ', "id": "override"}')
        self.fail_command("Chave JSON duplicada")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            self.write(extras=[(MOD, "duplicate")])
        self.fail_command("duplicados")
        self.write(module=b"\xff")
        self.fail_command("Validação portátil falhou")

    def test_manifest_metadata_and_host_contract_must_match(self):
        self.write()
        self.fail_command("perfil diverge", changes={"platforms": ["android"]})
        self.fail_command("perfil diverge", changes={"name": "Different"})
        self.write(manifest=dict(MANIFEST, api_version="3.1"))
        self.fail_command("API não suportada", changes={"api_version": "3.1"})
        self.write(manifest=dict(MANIFEST, minimum_keytune_version="99.0.0"))
        self.fail_command("requer KeyTune mais recente", changes={"minimum_keytune_version": "99.0.0"})
        self.write(manifest=dict(MANIFEST, isolation="process"))
        self.fail_command("perfil portátil explícito")


if __name__ == "__main__":
    unittest.main()
