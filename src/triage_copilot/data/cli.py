"""`triage-data`: download the archive, rebuild the splits and check them against the manifest."""

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

from triage_copilot.data.build import build, load_sources

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = "data/MANIFEST.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(sources: list[dict], raw_dir: Path) -> list[Path]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for s in sources:
        dest = raw_dir / s["name"]
        if not (dest.exists() and sha256_file(dest) == s["sha256"]):
            print(f"downloading {s['name']} ({s['bytes'] / 1e6:.0f} MB)", flush=True)
            tmp = dest.with_suffix(".part")
            with urllib.request.urlopen(s["url"]) as resp, tmp.open("wb") as out:
                shutil.copyfileobj(resp, out)
            if sha256_file(tmp) != s["sha256"]:
                tmp.unlink()
                sys.exit(f"checksum mismatch for {s['name']}: the CFPB file changed")
            tmp.replace(dest)
        paths.append(dest)
    return paths


def summarize(manifest: dict) -> str:
    lines = []
    for name, info in manifest["splits"].items():
        lines.append(f"{name:<11} {info['count']:>7,}  sha256 {info['sha256'][:16]}")
    for name, info in manifest["sampled"].items():
        if isinstance(info, dict):
            lines.append(f"{name:<11} {info['count']:>7,}")
    for path, digest in manifest["committed_files"].items():
        lines.append(f"{path}  sha256 {digest[:16]}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="triage-data")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--write-manifest", action="store_true", help="record the result as the manifest"
    )
    args = p.parse_args(argv)

    sources = load_sources(args.root / "config/sources.toml")
    zips = download(sources, args.root / "data/raw")
    manifest = build(zips, args.root, sources)
    print(summarize(manifest))

    path = args.root / MANIFEST
    # The independent PII set is built by `triage-privacy build-independent`, not from the CFPB
    # archive, so a rebuild keeps its pin.
    pinned = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if "pii_independent" in pinned:
        manifest["pii_independent"] = pinned["pii_independent"]
        file, digest = pinned["pii_independent"]["file"], pinned["pii_independent"]["sha256"]
        manifest["committed_files"][file] = digest
    if args.write_manifest:
        path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {MANIFEST}")
        return
    if json.loads(path.read_text(encoding="utf-8")) != manifest:
        sys.exit(f"MISMATCH: rebuilt data differs from {MANIFEST}")
    print(f"OK: counts and hashes match {MANIFEST}")
