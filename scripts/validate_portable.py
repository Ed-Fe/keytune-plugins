"""Inspect an API 3 JavaScript feed offline; never download, extract, or execute a package."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import io
import json
from pathlib import Path
import re
import stat
import sys
import types
import zipfile
import zlib

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "keytune-plugin.json"
MAX_FEED_BYTES = 1024 * 1024
MAX_ENTRIES = 500
MAX_ARCHIVE_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
MAX_MODULE_BYTES = 256 * 1024
MAX_MEMBERS = 12
PATH_PART = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}")
REPOSITORY_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
RELEASE_TAG = re.compile(r"v?[0-9][0-9A-Za-z.+-]{0,63}")
VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:[-+][0-9A-Za-z.-]+)?")
API_VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}")
FULL_COMMIT = re.compile(r"[0-9a-f]{40}")
SAFE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}")
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", re.IGNORECASE)
TEXT_FIELDS = {"name": 160, "author": 160, "version": 64, "description": 4096, "download_url": 2048,
               "api_version": 64, "minimum_keytune_version": 64}
REQUIRED_FIELDS = {"id", "name", "version", "author", "entrypoint", "api_version", "minimum_keytune_version",
                   "runtime", "platforms", "isolation", "permissions", "network_origins"}
OPTIONAL_FIELDS = {"description", "homepage", "license", "sources"}


class ValidationError(ValueError):
    """An invalid catalog entry or artifact."""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"Chave JSON duplicada: {key}")
        result[key] = value
    return result


def read_bounded(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValidationError(f"Arquivo excede o limite de {limit} bytes: {path.name}")
    return data


def reject_constant(value):
    raise ValidationError(f"Valor JSON inválido: {value}")


def strict_json(data):
    return json.loads(data.decode("utf-8", errors="strict"), object_pairs_hook=unique_keys,
                      parse_constant=reject_constant)


def load_document(path):
    return strict_json(read_bounded(path, MAX_FEED_BYTES))


def validate_feed(document):
    schema = load_document(ROOT / "catalog.schema.json")
    jsonschema.Draft202012Validator(schema).validate(document)
    entries = document["plugins"]
    if len(entries) > MAX_ENTRIES:
        raise ValidationError("Catálogo com entradas demais")
    seen = set()
    for entry in entries:
        plugin_id = entry["id"]
        if not SAFE_ID.fullmatch(plugin_id) or plugin_id in seen:
            raise ValidationError(f"ID inválido ou duplicado: {plugin_id}")
        seen.add(plugin_id)
        for name, limit in TEXT_FIELDS.items():
            value = entry.get(name, "" if name == "description" else None)
            if (not isinstance(value, str)
                or (name != "description" and not value.strip())
                or len(value.encode("utf-16-le")) // 2 > limit):
                raise ValidationError(f"{plugin_id}: campo {name} inválido")
        if (entry.get("runtime") != "javascript"
            or not API_VERSION.fullmatch(entry["api_version"])
            or int(entry["api_version"].split(".")[0]) != 3
            or not VERSION.fullmatch(entry["minimum_keytune_version"])
            or not VERSION.fullmatch(entry["version"])):
            raise ValidationError(f"{plugin_id}: catálogo portátil exige JavaScript e API 3 explícitos")
    return entries


def version_parts(value):
    return tuple(int(piece) for piece in re.match(r"[0-9]+(?:\.[0-9]+)+", value)[0].split("."))


def load_host(keytune):
    # Import trusted source from a reviewed app checkout. No GUI initializers or plugin code.
    source = keytune.resolve() / "src" / "player"
    if not (source / "plugins" / "manifest.py").is_file():
        raise ValidationError("--keytune deve indicar um checkout revisado do KeyTune")
    names = {"player": source, "player.plugins": source / "plugins"}
    # This CLI is a separate process; reject an unexpected prior import instead of
    # mixing code from different checkouts.
    if any(module.split(".")[0] == "player" for module in sys.modules):
        raise ValidationError("Módulos do KeyTune já carregados neste processo")
    for name, path in names.items():
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    manifest = importlib.import_module("player.plugins.manifest").PluginManifest
    contract = importlib.import_module("player.plugins.contract")
    constants = importlib.import_module("player.constants")
    if version_parts(contract.API_VERSION)[0] != 3:
        raise ValidationError("Referência do KeyTune não oferece o contrato da API 3")
    return manifest.from_dict, contract.API_VERSION, constants.APP_VERSION


def validate_provenance(document, entries):
    """Match a reviewed ledger to the bytes' official release identity, not network state."""
    if (not isinstance(document, dict) or set(document) != {"schema_version", "artifacts"}
        or type(document["schema_version"]) is not int or document["schema_version"] != 1
        or not isinstance(document["artifacts"], dict)):
        raise ValidationError("Registro de procedência inválido")
    records = document["artifacts"]
    if set(records) != {entry["id"] for entry in entries}:
        raise ValidationError("O registro de procedência deve corresponder aos IDs do catálogo")
    for entry in entries:
        plugin_id = entry["id"]
        record = records[plugin_id]
        if (not isinstance(record, dict)
            or set(record) != {"repository", "tag", "source_commit", "asset", "sha256"}
            or not all(isinstance(value, str) for value in record.values())):
            raise ValidationError(f"{plugin_id}: registro de procedência inválido")
        repository = record["repository"].split("/")
        asset = f"{plugin_id}-{entry['version']}.ktplugin"
        release_url = f"https://github.com/{record['repository']}/releases/download/{record['tag']}/{asset}"
        raw_url = f"https://raw.githubusercontent.com/{record['repository']}/{record['source_commit']}/packages/{asset}"
        if (len(repository) != 2 or not all(REPOSITORY_PART.fullmatch(segment) for segment in repository)
            or any(segment.endswith(".") for segment in repository)
            or not (
                (entry["download_url"] == release_url and RELEASE_TAG.fullmatch(record["tag"]))
                or (entry["download_url"] == raw_url and record["tag"] == "")
            )
            or not FULL_COMMIT.fullmatch(record["source_commit"])
            or record["asset"] != asset or record["sha256"] != entry["sha256"]
            or record["repository"].lower() != "ed-fe/keytune-plugins"
            ):
            raise ValidationError(f"{plugin_id}: URL, pacote ou SHA-256 diverge da procedência revisada")
    return records


def members(archive):
    infos = archive.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ValidationError("Pacote com entradas demais")
    seen = {}
    for info in infos:
        name = info.filename.rstrip("/")
        parts = name.split("/")
        mode_type = stat.S_IFMT(info.external_attr >> 16)
        allowed_type = stat.S_IFDIR if info.is_dir() else stat.S_IFREG
        if (info.orig_filename != info.filename or info.filename != name + ("/" if info.is_dir() else "")
            or len(parts) > 8 or not all(PATH_PART.fullmatch(part) and not part.endswith(".")
                                        and not RESERVED.fullmatch(part.split(".")[0]) for part in parts)
            or mode_type not in {0, allowed_type} or bool(info.flag_bits & 1)
            or info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
            or (info.is_dir() and info.file_size != 0)
            or (not info.is_dir() and not 0 <= info.file_size <= MAX_MODULE_BYTES)):
            raise ValidationError("Entrada ZIP inválida ou insegura")
        key = name.casefold()
        if key in seen:
            raise ValidationError("Caminhos ZIP duplicados")
        seen[key] = info
    seen_keys = set(seen)
    for key, info in seen.items():
        parts = key.split("/")
        prefixes = {"/".join(parts[:index]) for index in range(1, len(parts))}
        if any(not seen[prefix].is_dir() for prefix in prefixes & seen_keys):
            raise ValidationError("Conflito entre caminho ZIP e diretório")
    return infos


def parse_package(content, parse_manifest):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        infos = members(archive)
        files = {info.filename: info for info in infos if not info.is_dir()}
        if MANIFEST not in files or files[MANIFEST].file_size > MAX_MANIFEST_BYTES:
            raise ValidationError("Manifesto raiz ausente ou grande demais")
        # Open exact name, validate UTF-8, JSON duplicate keys and CRC, and parse metadata only.
        raw = strict_json(archive.read(files[MANIFEST]))
        if (not isinstance(raw, dict) or not REQUIRED_FIELDS <= raw.keys()
            or not raw.keys() <= REQUIRED_FIELDS | OPTIONAL_FIELDS
            or any(not isinstance(raw[key], str) or not raw[key].strip() or raw[key] != raw[key].strip()
                   for key in REQUIRED_FIELDS - {"platforms", "permissions", "network_origins"})
            or raw["isolation"] != "sandbox" or raw["runtime"] != "javascript"):
            raise ValidationError("Manifesto não declara um perfil portátil explícito")
        manifest = parse_manifest(raw)
        if set(files) != {MANIFEST, manifest.entrypoint}:
            raise ValidationError("O contrato inicial exige apenas o manifesto e o módulo principal")
        allowed_dirs = {"/".join(manifest.entrypoint.split("/")[:index]) + "/"
                        for index in range(1, len(manifest.entrypoint.split("/")))}
        if any(info.is_dir() and info.filename not in allowed_dirs for info in infos):
            raise ValidationError("Diretório ZIP fora do módulo principal")
        module = archive.read(files[manifest.entrypoint])
        if not module or b"\x00" in module:
            raise ValidationError("Módulo JavaScript inválido")
        module.decode("utf-8", errors="strict")
        return manifest


def validate_artifact(entry, record, directory, parse_manifest, host_api, host_version):
    if entry["download_url"].startswith("https://raw.githubusercontent.com/"):
        directory = directory / "packages"
    path = directory / record["asset"]
    if not path.is_file() or path.is_symlink() or path.resolve().parent != directory.resolve():
        raise ValidationError(f"{entry['id']}: pacote local ausente ou inválido")
    content = read_bounded(path, MAX_ARCHIVE_BYTES)
    if hashlib.sha256(content).hexdigest() != entry["sha256"]:
        raise ValidationError(f"{entry['id']}: SHA-256 não corresponde ao pacote")
    manifest = parse_package(content, parse_manifest)
    attributes = ("id", "version", "name", "author", "runtime", "api_version", "minimum_keytune_version")
    if (any(entry[key] != getattr(manifest, key) for key in attributes)
        or set(entry["platforms"]) != set(manifest.platforms)):
        raise ValidationError(f"{entry['id']}: perfil diverge do manifesto")
    if version_parts(manifest.api_version) > version_parts(host_api):
        raise ValidationError(f"{entry['id']}: API não suportada pela referência")
    if version_parts(manifest.minimum_keytune_version) > version_parts(host_version):
        raise ValidationError(f"{entry['id']}: requer KeyTune mais recente")


def validate(catalog, artifacts, provenance, keytune, *, hold_empty=False):
    entries = validate_feed(load_document(catalog))
    if hold_empty and entries:
        raise ValidationError("O catálogo portátil público deve ficar vazio até a aprovação dos dois apps")
    records = validate_provenance(load_document(provenance), entries)
    if entries:
        parse_manifest, api, version = load_host(keytune)
        for entry in entries:
            validate_artifact(entry, records[entry["id"]], artifacts, parse_manifest, api, version)
            print(f"OK offline: {entry['id']} {entry['version']}")
    print(f"Catálogo portátil válido: {len(entries)} plugin(s).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keytune", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=ROOT / "catalog-v3.json")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, default=ROOT / "portable-provenance.json")
    parser.add_argument("--hold-empty", action="store_true")
    args = parser.parse_args()
    try:
        validate(args.catalog, args.artifacts, args.provenance, args.keytune, hold_empty=args.hold_empty)
    except (ValueError, RuntimeError, OSError, zipfile.BadZipFile, zlib.error, jsonschema.ValidationError, RecursionError) as exc:
        parser.exit(1, f"Validação portátil falhou: {exc}\n")


if __name__ == "__main__":
    main()
