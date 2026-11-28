"""Exercise the nine new sonar types using a matching 2.4.0 editor and client."""

import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import holoocean
import numpy as np
from holoocean.util import get_holoocean_path

from upstream_editor import official_editor


RANGE_MIN = 0.3
RANGE_MAX = 12.0
RANGE_BINS = 192
AZIMUTH_BINS = 48
SONARS = (
    "RaycastSinglebeamSonar", "RaycastImagingSonar", "RaycastProfilingSonar",
    "SemanticRaycastSinglebeamSonar", "GPUSinglebeamSonar", "GPUImagingSonar",
    "GPUProfilingSonar", "RaycastSidescanSonar", "GPUSidescanSonar",
)


def make_sensor(name, floor):
    params = dict(RangeMin=RANGE_MIN, RangeMax=RANGE_MAX, RangeBins=RANGE_BINS,
                  AddSigma=0, MultSigma=0, WaterDensity=997, WaterSpeedSound=1480)
    if "Singlebeam" in name:
        params.update(OpeningAngle=8, RangeSigma=0)
        if "Raycast" in name:
            # At this range/bin size the client's automatic angular formula
            # evaluates acos above 1 for an 8-degree cone.
            params.update(OpeningAngleRes=1, CentralAngleRes=10)
    elif floor:
        # In 2.4.0 each sidescan sensor returns a single range-ordered lobe.
        params.update(Azimuth=16, Elevation=4)
    else:
        params.update(Azimuth=64, Elevation=2 if "Profiling" in name else 6,
                      AzimuthBins=AZIMUTH_BINS)
    if name.startswith("GPU"):
        params["ResolutionX"] = 512
    if name.startswith("Semantic"):
        params.update(UseTags=True, UseIds=False)
    pitch = 90 if floor else 0
    if name.startswith("Semantic"):
        # This implementation casts around its local -Z; all other forward
        # sonars here use their local +X axis.
        pitch = -90
    return dict(sensor_type=name, sensor_name=name, socket="COM", Hz=5,
                rotation=[0, pitch, 0], configuration=params)


def station(name, samples, sensor):
    frames = np.asarray(samples)
    frame = np.median(frames, axis=0)
    if name.startswith("Semantic"):
        expected = (RANGE_BINS, 5)
        profile = frame[:, 0]
    elif "Imaging" in name or "Profiling" in name:
        expected = (RANGE_BINS, AZIMUTH_BINS)
        # Aggregate only the central +/-4 deg to compare with the center range ray.
        angles = ((np.arange(AZIMUTH_BINS) + .5) / AZIMUTH_BINS - .5) * sensor["Azimuth"]
        profile = frame[:, abs(angles) <= 4].sum(axis=1)
    else:
        expected = (RANGE_BINS,)
        profile = frame
    positive = profile > 1e-7
    peak = None
    if np.any(positive):
        index = np.argmax(np.convolve(profile, [1, 1, 1], mode="same"))
        peak = round(float(RANGE_MIN + (index + .5) * (RANGE_MAX - RANGE_MIN) / RANGE_BINS), 4)
    result = dict(shape=list(frame.shape), expected_shape=list(expected), frames=len(frames),
                  finite=bool(np.isfinite(frames).all()), positive_range_bins=int(positive.sum()),
                  max_intensity=round(float(profile.max()), 6) if np.isfinite(profile).all() else None,
                  peak_m=peak)
    if name.startswith("Semantic"):
        # Unused label slots can have nonzero IDs and zero contribution.
        classes = [frame[:, col][frame[:, col + 1] > 1e-7] for col in (1, 3)]
        result["classes_with_positive_intensity"] = np.unique(np.concatenate(classes)).astype(int).tolist()
    return result


@contextmanager
def game(scenario):
    env = holoocean.make(scenario_cfg=scenario, show_viewport=False, frames_per_sec=False)
    try:
        yield env
    finally:
        try:
            env.__exit__(None, None, None)
        except subprocess.TimeoutExpired:
            # HoloOcean already terminated its child. A busy Windows editor can
            # take longer than the client's ten-second wait to release its files.
            env._world_process.wait(timeout=60)
            env.__exit__(None, None, None)


def trial(names, floor, material_control=False):
    scenario = holoocean.packagemanager.get_scenario("UuvCaveHeadlights-HoveringImagingSonar")
    scenario.pop("flashlight", None)
    agent = scenario["agents"][0]
    sensors = [make_sensor(name, floor) for name in names]
    if material_control:
        # Match water and wall impedance: the reflection coefficient should vanish.
        for sensor in sensors:
            sensor["configuration"].update(WaterDensity=3000, WaterSpeedSound=5000)
    config = {s["sensor_name"]: s["configuration"].copy() for s in sensors}
    agent["sensors"] = sensors + [
        dict(sensor_type="RangeFinderSensor", socket="COM",
             configuration=dict(LaserAngle=-90 if floor else 0, LaserMaxDistance=18)),
        dict(sensor_type="PoseSensor", socket="COM"), dict(sensor_type="CollisionSensor", socket="COM"),
    ]
    results = {s["sensor_name"]: dict(configuration=config[s["sensor_name"]], rotation=s["rotation"],
                                      stations=[]) for s in sensors}
    with game(scenario) as env:
        command = np.array([*agent["location"], *agent["rotation"]], dtype=np.float32)
        for approach in (False, True):
            if approach:
                command[2 if floor else 1] += -1 if floor else 1
            frames = {name: [] for name in names}
            rays = []
            collisions = 0
            for tick in range(135):
                state = env.step(command)
                collisions += int(state["CollisionSensor"][0])
                if tick < 93:
                    continue
                rays.append(float(state["RangeFinderSensor"][0]))
                for name in names:
                    if name in state:
                        frames[name].append(state[name].copy())
            for name in names:
                record = station(name, frames[name], config[name])
                record.update(ray_m=round(float(np.median(rays)), 4),
                              position_m=np.round(state["PoseSensor"][:3, 3].astype(float), 4).tolist(),
                              collision_ticks=collisions)
                results[name]["stations"].append(record)
    for name, result in results.items():
        first, last = result["stations"]
        result["ray_shift_m"] = round(first["ray_m"] - last["ray_m"], 4)
        result["echo_shift_m"] = None
        if first["peak_m"] is not None and last["peak_m"] is not None:
            result["echo_shift_m"] = round(first["peak_m"] - last["peak_m"], 4)
        if material_control:
            result["matched_impedance_suppressed_echo"] = (
                result["ray_shift_m"] > .65 and all(s["finite"] and s["max_intensity"] == 0
                    and s["shape"] == s["expected_shape"] for s in (first, last))
            )
        else:
            result["geometry_passed"] = (
                result["ray_shift_m"] > .65 and result["echo_shift_m"] is not None
                and abs(result["ray_shift_m"] - result["echo_shift_m"]) < .4
                and all(s["shape"] == s["expected_shape"] and s["finite"] and s["collision_ticks"] == 0
                        and abs(s["peak_m"] - s["ray_m"]) < .45 for s in (first, last))
            )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--sensors", nargs="+", choices=SONARS, default=SONARS)
    parser.add_argument("--packaged", action="store_true",
                        help="Launch the installed 2.4.0 CaveWorld package through holoocean.make.")
    controls = parser.add_mutually_exclusive_group()
    controls.add_argument("--rock-control", action="store_true",
                        help="Editor-only positive control: assign the cave actor a temporary Rock tag.")
    controls.add_argument("--material-control", action="store_true",
                          help="Use the CSV rock impedance for the medium to suppress the wall echo.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if (Path(holoocean.__file__).resolve().parent != args.checkout.resolve() / "client/src/holoocean"
            or holoocean.__version__ != "2.4.0"):
        parser.error("Load the matching 2.4.0 client by setting PYTHONPATH to checkout/client/src.")
    filename = "upstream_sonar_240_packaged.json" if args.packaged else "upstream_sonar_240.json"
    if args.rock_control:
        if args.packaged:
            parser.error("The transient Rock positive control runs only in the editor.")
        args.sensors = ("SemanticRaycastSinglebeamSonar",)
        filename = "upstream_semantic_sonar_240_control.json"
    if args.material_control:
        args.sensors = ("RaycastImagingSonar", "GPUImagingSonar")
        variant = "_packaged" if args.packaged else ""
        filename = f"upstream_sonar_material_240{variant}.json"
    output = args.output or Path(__file__).parent / "results" / filename
    commit = subprocess.check_output(["git", "-C", str(args.checkout), "rev-parse", "HEAD"], text=True).strip()
    report = dict(version=holoocean.__version__, engine_commit=commit, world="UuvCaveHeadlights",
                  mode="Packaged Windows game" if args.packaged else "Unreal Editor standalone",
                  lights="off", actor_tags="temporary Rock override" if args.rock_control else "as saved in the level",
                  material="The official source project lists cave material M_URockA at 3000 kg/m3 and 5000 m/s. "
                           "Echo shifts validate geometry. Intensity has no field calibration.",
                  results={})
    if args.packaged:
        binary = Path(holoocean.packagemanager.get_binary_path_for_package("CaveWorld")).resolve()
        content = binary.parents[2] / "Content"
        toc = content / "Paks/Holodeck-Windows.utoc"
        index = toc.read_bytes()
        files = ("UuvCaveHeadlights.umap", "GTMaterial.uasset", "DepthRayMatIndexMaterial.uasset",
                 "DepthEffectMaterial_GLSL.uasset", "DepthEffectMaterial.uasset")
        with binary.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        package_dir = (Path(get_holoocean_path()) / "worlds/CaveWorld").resolve()
        report["package"] = dict(executable=binary.relative_to(package_dir).as_posix(), sha256=digest,
                                 index=toc.relative_to(package_dir).as_posix(),
                                 named_entries={f: f.encode() + b"\x00" in index for f in files})
        if not report["package"]["named_entries"]["UuvCaveHeadlights.umap"]:
            raise RuntimeError("The expected cave map was absent from the readable package index.")
    launch = subprocess.Popen

    def launch_with_rock(cmd, **kwargs):
        if isinstance(cmd, list) and "-game" in cmd:
            actor = "/Game/CaveWorld/UuvCaveHeadlights.UuvCaveHeadlights:PersistentLevel.StaticMeshActor_0"
            # The level is reloaded during reset. Apply only to the replacement object in this process.
            command = "defer " * 20 + f"set {actor} Tags (Rock)"
            cmd = subprocess.list2cmdline(cmd) + f' -ExecCmds="{command}"'
        return launch(cmd, **kwargs)

    override = patch("subprocess.Popen", launch_with_rock) if args.rock_control else nullcontext()
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp, override:
        runtime = nullcontext() if args.packaged else official_editor(args.checkout, log_dir=temp)
        with runtime:
            run_groups(args, report, temp, output)


def run_groups(args, report, temp, output):
    # Separate capture types keep the GPU allocation bounded at scenario startup.
    for group_name in ("forward raycast", "forward GPU", "sidescan"):
        floor = group_name == "sidescan"
        if floor:
            names = [n for n in args.sensors if "Sidescan" in n]
        else:
            names = [n for n in args.sensors if "Sidescan" not in n
                     and n.startswith("GPU") == (group_name == "forward GPU")]
        if not names:
            continue
        group = trial(names, floor, args.material_control)
        report["results"].update(group)
        for name, result in group.items():
            verdict = "matched_impedance_suppressed_echo" if args.material_control else "geometry_passed"
            print(name, result[verdict], [r["peak_m"] for r in result["stations"]],
                  [r["ray_m"] for r in result["stations"]], flush=True)
        messages = set()
        for log in Path(temp).glob("*.log"):
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                if any(key in line for key in ("GetImpedanceFromMap::", "DepthRayMatIndexMaterial not found",
                                                "materials map not found")):
                    messages.add(line.split("LogHolodeck:")[-1].strip())
        if not args.packaged:
            report["material_messages"] = sorted(messages)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
