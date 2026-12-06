import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import jsonschema

from scripts.validate_catalog import validate_compatibility

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((ROOT / "catalog.schema.json").read_text(encoding="utf-8"))


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.entry = dict(CATALOG["plugins"][0])
        self.legacy_manifest = SimpleNamespace(api_version="2.0", minimum_keytune_version="2.0.0")

    def validate(self, entry):
        jsonschema.Draft202012Validator(SCHEMA).validate({"schema_version": 1, "plugins": [entry]})

    def test_old_and_explicit_windows_profiles_validate(self):
        self.validate(self.entry)
        validate_compatibility(self.entry, self.legacy_manifest, "2.0", "2.6.1")
        legacy = {key: value for key, value in self.entry.items()
                  if key not in {"runtime", "platforms", "api_version", "minimum_keytune_version"}}
        self.validate(legacy)
        validate_compatibility(legacy, self.legacy_manifest, "2.0", "2.6.1")

    def test_python_cannot_claim_android_and_profile_must_be_complete(self):
        with self.assertRaises(jsonschema.ValidationError):
            self.validate(dict(self.entry, platforms=["android", "windows"]))
        with self.assertRaises(jsonschema.ValidationError):
            self.validate({key: value for key, value in self.entry.items() if key != "api_version"})

    def test_catalog_claims_must_match_package(self):
        with self.assertRaisesRegex(ValueError, "diverge"):
            validate_compatibility(dict(self.entry, api_version="2.1"), self.legacy_manifest, "2.0", "2.6.1")
        with self.assertRaisesRegex(ValueError, "incompatível"):
            validate_compatibility(self.entry, self.legacy_manifest, "3.0", "3.0.0")

    def test_portable_profile_and_future_api_gate(self):
        entry = dict(self.entry, runtime="javascript", platforms=["windows", "android"], api_version="3.1")
        manifest = SimpleNamespace(runtime="javascript", platforms=("android", "windows"),
                                   api_version="3.1", minimum_keytune_version="2.0.0")
        self.validate(entry)
        with self.assertRaisesRegex(ValueError, "incompatível"):
            validate_compatibility(entry, manifest, "3.0", "3.0.0")
        validate_compatibility(entry, manifest, "3.1", "3.0.0")


if __name__ == "__main__":
    unittest.main()
