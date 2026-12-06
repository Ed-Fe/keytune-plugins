"""Build the example .ktplugin reproducibly, without executing its module."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

root = Path(__file__).resolve().parent
parser = ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", type=Path, default=root.parent.parent / "packages")
args = parser.parse_args()
manifest_path = root / "keytune-plugin.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
args.output_dir.mkdir(parents=True, exist_ok=True)
archive_path = args.output_dir / f"{manifest['id']}-{manifest['version']}.ktplugin"
with ZipFile(archive_path, "w") as archive:
    for name in ("keytune-plugin.json", "plugin.mjs"):
        member = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        member.create_system = 3
        member.external_attr = 0o100644 << 16
        content = (root / name).read_text(encoding="utf-8").encode("utf-8")
        archive.writestr(member, content, compress_type=ZIP_STORED)
print(f"{hashlib.sha256(archive_path.read_bytes()).hexdigest()}  {archive_path.name}")
