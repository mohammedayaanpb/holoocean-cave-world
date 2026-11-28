"""Prepare the UUV Cave World STL used by build_level.py.

Run with Python 3.12, numpy==1.26.4 and fast-simplification==0.2.0.
Example: python prepare_mesh.py --source .mesh-cache/seabed.stl --output .mesh-cache/seabed-110k.stl
The source file is downloaded from the pinned upstream revision when absent.
The output retains the STL's coordinate system. build_level.py applies the Gazebo transform.
"""

import argparse
import hashlib
from pathlib import Path
import shutil
import struct
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import fast_simplification
import numpy as np


REVISION = "c1d2e0da3b5d1d3a9c0e26a2f55f8625709fe250"
URL = (
    f"https://raw.githubusercontent.com/Paul-antoineLeTolguenec/uuv_cave_world/{REVISION}/"
    "models/tutorial_seabed/meshes/seabed.stl"
)
SOURCE_SHA256 = "168b971d3d8eec12f71fdad1a47ed1a6b9872fe7de005370d500bfe0df71ab36"
SOURCE_SIZE = 93_301_784
TARGET_FACES = 110_000
STL_RECORD = np.dtype([("normal", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")])


def check_source(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if path.stat().st_size != SOURCE_SIZE or digest != SOURCE_SHA256:
        raise ValueError(f"Source mesh at {path} failed the upstream size or SHA-256 check.")


def fetch_source(path):
    if path.exists():
        check_source(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with urlopen(URL, timeout=60) as response, staging.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        check_source(staging)
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def reduce_mesh(source, output):
    faces = np.memmap(source, mode="r", dtype=STL_RECORD, offset=84)
    coordinates = np.ascontiguousarray(faces["vertices"]).reshape(-1, 3)
    points, indices = np.unique(coordinates, axis=0, return_inverse=True)
    points, triangles = fast_simplification.simplify(
        points, indices.reshape(-1, 3).astype(np.int32), target_count=TARGET_FACES
    )
    if len(triangles) != TARGET_FACES:
        raise RuntimeError(f"Simplifier returned {len(triangles)} faces, expected {TARGET_FACES}.")
    vertices = points[triangles]
    normals = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
    result = np.zeros(len(triangles), dtype=STL_RECORD)
    result["vertices"] = vertices
    result["normal"] = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-20)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with staging.open("wb") as stream:
            stream.write(b"QEM reduction of uuv_cave_world seabed.stl".ljust(80, b"\0"))
            stream.write(struct.pack("<I", len(result)))
            result.tofile(stream)
        staging.replace(output)
    finally:
        staging.unlink(missing_ok=True)
    with output.open("rb") as stream:
        print(f"{output} ({len(result):,} faces, SHA-256 {hashlib.file_digest(stream, 'sha256').hexdigest()})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Cache path for the original seabed.stl")
    parser.add_argument("--output", required=True, type=Path, help="Destination for the reduced binary STL")
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("Source and output paths must differ.")
    fetch_source(args.source)
    reduce_mesh(args.source, args.output)


if __name__ == "__main__":
    main()
