"""Validate packages with KeyTune's installer without loading plugin code."""

import argparse
import importlib
import json
from pathlib import Path
import re
import sys
import tempfile
import types

import jsonschema

def numeric_version(value, pieces):
    numbers = re.match(r"^[0-9]+(?:\.[0-9]+)+", value)
    if not numbers:
        raise ValueError(f"Versão inválida: {value}")
    result = tuple(int(part) for part in numbers.group().split("."))
    if len(result) != pieces:
        raise ValueError(f"Versão inválida: {value}")
    return result


def validate_compatibility(entry, manifest, api_version, app_version):
    """Check published bytes against the profile, and the pinned host without executing code."""
    plugin_api = numeric_version(manifest.api_version, 2)
    host_api = numeric_version(api_version, 2)
    if plugin_api[0] != host_api[0] or plugin_api[1] > host_api[1]:
        raise ValueError(f"{entry['id']}: API incompatível com a referência do catálogo")
    if numeric_version(manifest.minimum_keytune_version, 3) > numeric_version(app_version, 3):
        raise ValueError(f"{entry['id']}: requer KeyTune mais recente")
    runtime = getattr(manifest, "runtime", "python")
    platforms = set(getattr(manifest, "platforms", ("windows",)))
    # Older published archives have no platform/runtime properties.
    if "runtime" not in entry:
        if runtime != "python" or platforms != {"windows"}:
            raise ValueError(f"{entry['id']}: pacote portátil exige perfil de compatibilidade explícito")
        return
    if (entry["runtime"] != runtime or set(entry["platforms"]) != platforms
        or entry["api_version"] != manifest.api_version
        or entry["minimum_keytune_version"] != manifest.minimum_keytune_version):
        raise ValueError(f"{entry['id']}: perfil do catálogo diverge do manifesto")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--keytune', type=Path, required=True)
    parser.add_argument('--catalog', type=Path, default=Path('catalog.json'))
    parser.add_argument('--require-api-major', type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    document = json.loads(args.catalog.read_text(encoding='utf-8'))
    schema = json.loads((root / 'catalog.schema.json').read_text(encoding='utf-8'))
    jsonschema.Draft202012Validator(schema).validate(document)

    # Load only the dependency-free validation modules, bypassing GUI/service
    # imports in package initializers. Never import an installed plugin.
    source = args.keytune.resolve() / 'src' / 'player'
    for name, path in [('player', source), ('player.plugins', source / 'plugins')]:
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    marketplace = importlib.import_module('player.plugins.marketplace')
    installer = importlib.import_module('player.plugins.installer')
    constants = importlib.import_module('player.constants')
    api = importlib.import_module('player.plugins.api')
    entries = marketplace.parse_catalog(json.dumps(document))

    profiles = {entry["id"]: entry for entry in document["plugins"]}
    if args.require_api_major is not None:
        for entry in document["plugins"]:
            version = entry.get("api_version")
            if version is None or numeric_version(version, 2)[0] != args.require_api_major:
                raise ValueError(f"{entry['id']}: perfil não pertence à versão deste catálogo")

    with tempfile.TemporaryDirectory(prefix='keytune-catalog-') as temporary:
        directory = Path(temporary)
        for entry in entries:
            archive = directory / (entry.id + '.ktplugin')
            installer.download_package(entry.download_url, archive)
            manifest = installer.install_archive(
                archive, directory / 'plugins', expected_sha256=entry.sha256,
                expected_plugin_id=entry.id, expected_version=entry.version,
            )
            validate_compatibility(profiles[entry.id], manifest, api.API_VERSION, constants.APP_VERSION)
            if manifest.name != entry.name or manifest.author != entry.author:
                raise ValueError(f'{entry.id}: nome/autor divergem do manifesto')
            print(f'OK: {entry.id} {entry.version}')
    print(f'Catálogo válido: {len(entries)} plugin(s).')


if __name__ == '__main__':
    main()
