#!/usr/bin/env python3
"""Sanity checks for this Umbrel app store. Prints every problem and exits 1 if there are any."""
import re
import sys
from pathlib import Path

import yaml

root = Path(__file__).resolve().parent.parent
store_id = yaml.safe_load((root / "umbrel-app-store.yml").read_text())["id"]
problems = []
ports = {}

apps = sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith(f"{store_id}-"))
if not apps:
    problems.append(f"no app folders start with '{store_id}-'")

for app_dir in apps:
    name = app_dir.name
    manifest_file, compose_file = app_dir / "umbrel-app.yml", app_dir / "docker-compose.yml"
    if not manifest_file.exists() or not compose_file.exists():
        problems.append(f"{name}: needs both umbrel-app.yml and docker-compose.yml")
        continue
    manifest = yaml.safe_load(manifest_file.read_text()) or {}
    services = (yaml.safe_load(compose_file.read_text()) or {}).get("services") or {}

    # Umbrel only lists apps whose id matches the folder and starts with the store id
    if manifest.get("id") != name:
        problems.append(f"{name}: id '{manifest.get('id')}' must match the folder name")

    port = manifest.get("port")
    if not isinstance(port, int) or port in (80, 443):
        problems.append(f"{name}: port '{port}' must be a number other than 80 or 443")
    elif port in ports:
        problems.append(f"{name}: port {port} is already used by {ports[port]}")
    else:
        ports[port] = name

    # Apps on host networking (Scrypted) have no proxy; every other app needs one pointing at a real service
    host_only = all((spec or {}).get("network_mode") == "host" for spec in services.values())
    if not host_only:
        host = str(((services.get("app_proxy") or {}).get("environment") or {}).get("APP_HOST", ""))
        match = re.fullmatch(rf"{re.escape(name)}_(.+)_1", host)
        if not match or match.group(1) not in services:
            problems.append(f"{name}: app_proxy APP_HOST '{host}' must be {name}_<service>_1")

    # Pinned images can't change under you; the version must follow the main image so updates show up
    for svc, spec in services.items():
        image = str((spec or {}).get("image") or "")
        if svc != "app_proxy" and "@sha256:" not in image:
            problems.append(f"{name}: '{svc}' image must be pinned by digest: {image or 'missing'}")
    annotation = re.search(r"# renovate: datasource=\S+ depName=(\S+)", manifest_file.read_text())
    if annotation:
        version = str(manifest.get("version", "")).split("-")[0]
        tags = [str(s.get("image")).split("@")[0].rsplit(":", 1)[-1] for s in services.values()
                if str((s or {}).get("image", "")).startswith(annotation.group(1) + ":")]
        if not tags:
            problems.append(f"{name}: no service uses {annotation.group(1)}")
        for tag in tags:
            if version not in tag:
                problems.append(f"{name}: image tag {tag} doesn't match version {manifest.get('version')}")

if problems:
    print(f"{len(problems)} problem(s):")
    print("\n".join(f"  - {p}" for p in problems))
    sys.exit(1)
print(f"All {len(apps)} apps look good (store '{store_id}').")
