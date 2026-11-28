"""Measure a HoloOcean trajectory against the original uuv_cave_world STL."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from trimesh.triangles import closest_point


ROOT = Path(__file__).resolve().parents[1]


def analyze(measurements, source):
    with np.load(measurements, allow_pickle=False) as data:
        measured = np.asarray(data["trajectory_m"], dtype=float)
    if measured.ndim != 2 or measured.shape[1] != 3 or len(measured) == 0 or not np.isfinite(measured).all():
        raise ValueError("A finite nonempty N x 3 measured trajectory is required.")
    with source.open("rb") as mesh:
        checksum = hashlib.file_digest(mesh, "sha256").hexdigest()
    if checksum != "168b971d3d8eec12f71fdad1a47ed1a6b9872fe7de005370d500bfe0df71ab36":
        raise ValueError("Source mesh differs from the full-resolution upstream asset.")
    record = np.dtype([("normal", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")])
    triangles = np.memmap(source, mode="r", offset=84, dtype=record)["vertices"].astype(np.float64)
    centers = triangles.mean(axis=1)
    radii = np.max(np.linalg.norm(triangles - centers[:, None], axis=2), axis=1)
    max_radius = float(radii.max())
    tree = cKDTree(centers)
    positions = [measured[0]]
    for a, b in zip(measured, measured[1:]):
        distance = np.linalg.norm(b - a)
        if distance:
            positions.extend(np.linspace(a, b, int(np.ceil(distance / 0.1)) + 1)[1:])
    positions = np.asarray(positions)
    source_positions = (positions - [0., 0., -40.]) / 5.
    distances = []
    for p in source_positions:
        upper, _ = tree.query(p)
        # Every centroid belongs to its triangle. This upper bound and the
        # centroid bounding radius exclude only triangles farther than the closest one.
        ids = np.asarray(tree.query_ball_point(p, upper + max_radius + 1e-10))
        ids = ids[np.linalg.norm(centers[ids] - p, axis=1) - radii[ids] <= upper + 1e-10]
        projections = closest_point(triangles[ids], np.broadcast_to(p, (len(ids), 3)))
        distances.append(5. * np.min(np.linalg.norm(projections - p, axis=1)))
    distances = np.asarray(distances)
    gaps = np.linalg.norm(np.diff(positions, axis=0), axis=1)
    step = float(gaps.max(initial=0))
    closest = int(distances.argmin())
    return {
        "source": source.name, "source_sha256": checksum, "source_triangles": len(triangles),
        "trajectory_input": measurements.name, "measured_pose_samples": len(measured),
        "distance_samples": len(positions), "maximum_sample_spacing_m": step,
        "minimum_sampled_center_distance_m": float(distances[closest]),
        "closest_sample_holoocean_flu_m": positions[closest].tolist(),
        "sampling_error_bound_m": step / 2.,
        "interpolated_polyline_minimum_center_clearance_lower_bound_m": float(distances[closest] - step/2.),
        "interpretation": "Euclidean distance from the vehicle pose origin to the full-resolution STL. Consecutive measured poses are connected by straight segments. Exact point-to-triangle distances at the sample positions bound clearance along this polyline using the 1-Lipschitz distance function. Vehicle hull extent and unobserved motion between ticks are excluded.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    results = ROOT / "results"
    parser.add_argument("--measurements", type=Path, default=results/"measurements.npz")
    parser.add_argument("--source", type=Path, default=ROOT/".mesh-cache"/"seabed.stl")
    parser.add_argument("--output", type=Path, default=ROOT/"run-results"/"source_clearance.json")
    args = parser.parse_args()
    report = analyze(args.measurements, args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(args.output, report["interpolated_polyline_minimum_center_clearance_lower_bound_m"])


if __name__ == "__main__":
    main()
