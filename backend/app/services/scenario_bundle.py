"""Bounded scenario imports; repository fixtures remain read-only."""

from __future__ import annotations

import json
import os
import stat
import uuid
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

import yaml
from fastapi import HTTPException

from app.core.config import settings

MAX_UPLOAD = 5 * 1024**2
MAX_EXTRACTED = 10 * 1024**2
MAX_ENTRIES = 128


def bundle_root() -> Path:
    return Path(os.environ.get("CR_SCENARIO_BUNDLES_DIR", "/srv/scenario-bundles"))


def assets_path(assets_dir: str | None, slug: str) -> Path:
    if assets_dir and assets_dir.startswith("upload:"):
        return bundle_root() / uuid.UUID(assets_dir.removeprefix("upload:")).hex
    return settings.topologies_dir / (assets_dir or slug)


def decode_yaml(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise HTTPException(422, "Topology phải là UTF-8") from exc


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"JSON không hỗ trợ {value}")


def decode_json_as_yaml(data: bytes) -> str:
    text = decode_yaml(data)
    try:
        return yaml.safe_dump(
            json.loads(text, parse_constant=_reject_json_constant),
            sort_keys=False,
            allow_unicode=True,
        )
    except (ValueError, RecursionError, yaml.YAMLError) as exc:
        raise HTTPException(422, "Topology JSON không hợp lệ") from exc


def unpack(data: bytes, destination: Path) -> str:
    written = 0
    seen: set[PurePosixPath] = set()
    topology: bytes | None = None
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXTRACTED:
                raise HTTPException(413, "Bundle vượt giới hạn giải nén")
            for entry in entries:
                path = PurePosixPath(entry.filename)
                kind = stat.S_IFMT(entry.external_attr >> 16)
                is_dir = entry.is_dir()
                if (
                    not path.parts
                    or path.is_absolute()
                    or ".." in path.parts
                    or "\\" in entry.filename
                    or path in seen
                    or kind not in {0, stat.S_IFDIR if is_dir else stat.S_IFREG}
                    or entry.flag_bits & 1
                    or (path != PurePosixPath("topology.yaml") and path.parts[0] != "configs")
                    or (path == PurePosixPath("configs") and not is_dir)
                ):
                    raise HTTPException(422, "Bundle có mục không hợp lệ")
                seen.add(path)
                target = destination.joinpath(*path.parts)
                if is_dir:
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if path == PurePosixPath("topology.yaml"):
                    with archive.open(entry) as stream:
                        topology = stream.read(MAX_EXTRACTED - written + 1)
                    written += len(topology)
                    if written > MAX_EXTRACTED:
                        raise HTTPException(413, "Bundle vượt giới hạn giải nén")
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as stream, target.open("xb") as file:
                    while chunk := stream.read(65536):
                        written += len(chunk)
                        if written > MAX_EXTRACTED:
                            raise HTTPException(413, "Bundle vượt giới hạn giải nén")
                        file.write(chunk)
    except (
        BadZipFile,
        NotImplementedError,
        RuntimeError,
        ValueError,
        FileExistsError,
        NotADirectoryError,
        IsADirectoryError,
    ) as exc:
        raise HTTPException(422, "Bundle ZIP không hợp lệ") from exc
    if topology is None:
        raise HTTPException(422, "Thiếu topology.yaml ở gốc bundle")
    return decode_yaml(topology)
