import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
NAME = PACKAGE["name"]


def add(archive, name, data):
    item = ZipInfo(f"{NAME}/{name}")
    item.create_system = 3
    item.external_attr = 0o100644 << 16
    archive.writestr(item, data, compress_type=ZIP_DEFLATED)


def build_zip(destination):
    # Keep an explicit allowlist for the ZIP so runtime data never travels with the plugin.
    decky_api = ROOT / "node_modules" / "@decky" / "api"
    api_version = json.loads((decky_api / "package.json").read_text(encoding="utf-8"))["version"]
    if api_version != "1.1.3":
        raise SystemExit("Review the @decky/api attribution and source build configuration before distributing.")
    source_map = json.loads((ROOT / "dist/index.js.map").read_text(encoding="utf-8"))
    allowed = ("/node_modules/@decky/api/", "/node_modules/qrcode.react/")
    unexpected = [source for source in source_map["sources"]
                  if "/node_modules/" in source and not any(part in source for part in allowed)]
    if unexpected:
        raise SystemExit("The bundle contains new dependencies. Review their licenses.")
    bundle = (ROOT / "dist/index.js").read_bytes()
    bundle = b"\n".join(line for line in bundle.split(b"\n") if not line.startswith(b"//# sourceMappingURL="))
    with ZipFile(destination, "w") as archive:
        add(archive, "dist/index.js", bundle)
        paths = ["LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "main.py", "plugin.json",
                 "package.json", "pnpm-lock.yaml", "tsconfig.json", "rollup.config.js", "scripts/package.py"]
        for pattern in ("py_modules/**/*.py", "src/*.ts", "src/*.tsx", "src/*.mjs", "tests/test_*.py",
                        "tests/frontend.test.mjs", "tests/opencode_smoke.py"):
            paths.extend(str(path.relative_to(ROOT)) for path in sorted(ROOT.glob(pattern)))
        for name in paths:
            add(archive, name, (ROOT / name).read_bytes())
        add(archive, "licenses/decky-api-tsconfig.json", (ROOT / "licenses/decky-api-tsconfig.json").read_bytes())
        license_sources = sorted((decky_api / "src").glob("*.ts"))
        if not license_sources:
            raise SystemExit("The corresponding @decky/api source code is missing.")
        for source in [decky_api / "LICENSE", decky_api / "README.md", decky_api / "package.json", *license_sources]:
            add(archive, f"licenses/decky-api/{source.relative_to(decky_api)}", source.read_bytes())
        add(archive, "licenses/decky-api/tsconfig.json", (ROOT / "licenses/decky-api-tsconfig.json").read_bytes())


def main():
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    destination = artifacts / f"{NAME}-v{PACKAGE['version']}.zip"
    temporary = destination.with_suffix(".tmp")
    try:
        build_zip(temporary)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(".zip.sha256").write_text(f"{digest}  {destination.name}\n", encoding="ascii")
    print(destination.relative_to(ROOT))


if __name__ == "__main__":
    main()
