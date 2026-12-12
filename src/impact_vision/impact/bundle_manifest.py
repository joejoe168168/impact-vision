"""Unsigned checksums for offline internal deliverables, never proof of authorship.

Only listed regular files beside the manifest are read. A match says nothing
about extra files, the trustworthiness of the manifest, or the underlying data.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path, PureWindowsPath
from typing import Any, BinaryIO

from impact_vision.utils.fs import atomic_write_text

_MAX_BYTES = 1024 * 1024
_MAX_FILES = 256


class BundleError(ValueError):
    """An unsafe or inconsistent bundle. Messages must not include document contents."""


def _key(name: str) -> str:
    # Be safe when a bundle is moved between POSIX and Windows machines.
    if (not isinstance(name, str) or not name or not name.isprintable()
            or name.endswith((" ", ".")) or re.search(r'[<>:"/\\|?*]', name)
            or PureWindowsPath(name).is_reserved()):
        raise BundleError("Unsafe filename: expected a plain artifact basename.")
    return unicodedata.normalize("NFC", name).casefold()


def check_destinations(folder: Path, stem: str, suffixes: Sequence[str]) -> None:
    """Preflight just the planned filenames before rendering into a trusted directory."""
    if stem in (".", ".."):
        raise BundleError("Unsafe basename.")
    for suffix in suffixes:
        name = f"{stem}_{suffix}"
        _key(name)
        try:
            info = (folder / name).lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise BundleError(f"Unsafe output destination: {name}")


def _check_names(manifest: Path, names: list[str]) -> None:
    if not 1 <= len(names) <= _MAX_FILES:
        raise BundleError("Expected a nonempty list of at most 256 artifacts.")
    seen = {_key(manifest.name)}
    for name in names:
        key = _key(name)
        if key in seen:
            raise BundleError("Duplicate artifact name or manifest self-reference.")
        seen.add(key)


def _regular(path: Path) -> BinaryIO:
    """Check the file type before opening and the identity before reading."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise BundleError(f"Not a regular file: {path.name}")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        stream = os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb")
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            stream.close()
            raise BundleError(f"File changed while opening: {path.name}")
        return stream
    except FileNotFoundError as exc:
        raise BundleError(f"Missing file: {path.name}") from exc
    except OSError as exc:
        raise BundleError(f"Cannot read file: {path.name}") from exc


def _entry(path: Path) -> dict[str, Any]:
    size = 0
    digest = hashlib.sha256()
    with _regular(path) as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return {"name": path.name, "size_bytes": size, "sha256": digest.hexdigest()}


def write_bundle_manifest(manifest: Path, files: Sequence[Path], *, audience: str) -> None:
    """Record exactly the completed artifacts, never a directory listing."""
    if audience not in ("full", "ic"):
        raise BundleError("Manifests are for internal editions only.")
    if manifest.is_symlink() or any(p.parent != manifest.parent for p in files):
        raise BundleError("Expected the manifest and all artifacts in the same folder.")
    _check_names(manifest, [p.name for p in files])
    try:
        release = version("impact-vision")
    except PackageNotFoundError:
        release = "0.0.0+unknown"
    payload = {
        "schema_version": 1,
        "impact_vision_version": release,
        "audience": audience,
        "files": [_entry(p) for p in sorted(files, key=lambda p: p.name)],
    }
    text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    atomic_write_text(manifest, text, mode=0o600)


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise BundleError("Duplicate field in manifest.")
    return fields


def verified_snapshot(manifest: str | Path) -> tuple[dict[str, Any], str]:
    """Return the checked internal manifest and the SHA-256 of those exact bytes."""
    path = Path(manifest)
    _key(path.name)
    with _regular(path) as stream:
        raw = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise BundleError("Manifest exceeds 1 MiB.")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)
    except BundleError:
        raise
    except (ValueError, RecursionError) as exc:
        raise BundleError("Invalid manifest JSON.") from exc
    if (not isinstance(data, dict)
            or set(data) != {"schema_version", "impact_vision_version", "audience", "files"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or not isinstance(data["impact_vision_version"], str) or not data["impact_vision_version"].strip()
            or data["audience"] not in ("full", "ic") or not isinstance(data["files"], list)):
        raise BundleError("Invalid or unsupported bundle manifest.")
    entries = data["files"]
    for item in entries:
        if (not isinstance(item, dict) or set(item) != {"name", "size_bytes", "sha256"}
                or type(item["size_bytes"]) is not int or item["size_bytes"] < 0
                or not isinstance(item["sha256"], str) or not re.fullmatch("[a-f0-9]{64}", item["sha256"])):
            raise BundleError("Invalid artifact entry in manifest.")
    # Validate the entire index before attempting to open any artifact.
    _check_names(path, [item["name"] for item in entries])
    for item in entries:
        if _entry(path.parent / item["name"]) != item:
            raise BundleError(f"Modified file: {item['name']}")
    return data, hashlib.sha256(raw).hexdigest()


def verify_bundle(manifest: str | Path) -> int:
    """Check all listed siblings offline. Return the count or raise BundleError."""
    data, _ = verified_snapshot(manifest)
    return len(data["files"])
