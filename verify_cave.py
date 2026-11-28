"""Drive a HoveringAUV through UuvCave and compare imaging sonar to the cave walls.

Run with the HoloOcean Python environment after registering the CaveWorld package.
The expected ranges in cave_route.json are independent first intersections with
the source STL, measured in HoloOcean's right-handed, metre-based world frame.
"""

import argparse
import json
import math
from pathlib import Path

import holoocean
import numpy as np


HERE = Path(__file__).resolve().parent
SCENARIO = HERE / "UuvCave-HoveringImagingSonar.json"
ROUTE = HERE / "cave_route.json"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def central_echo_range(image, config):
    """Estimate the dominant return near boresight, without using the expected range."""
    require(image.shape == (config["RangeBins"], config["AzimuthBins"]),
            f"Unexpected imaging sonar shape {image.shape}")
    require(np.isfinite(image).all(), "Non-finite imaging sonar intensity")
    bins = image.shape[1]
    bearings = ((np.arange(bins) + 0.5) / bins - 0.5) * config["Azimuth"]
    # A modest sector accommodates octree sampling. Aggregate intensity and smooth
    # across three range bins so a lone bright pixel cannot set the wall range.
    profile = image[:, np.abs(bearings) <= 4].sum(axis=1)
    require(float(profile.max()) > 1e-7, "No wall echoes within four degrees of boresight")
    summed = np.convolve(profile, [1, 1, 1], mode="same")
    index = int(np.argmax(summed))
    bin_width = (config["RangeMax"] - config["RangeMin"]) / len(profile)
    return float(config["RangeMin"] + (index + 0.5) * bin_width)


def check_view(frame, number, output_dir):
    # Unreal's framebuffer is BGRA. Exclude the margins so HUD text alone
    # cannot make a black scene pass.
    rgb = frame[:, :, 2::-1].copy()
    height, width = rgb.shape[:2]
    center = rgb[height // 10:-height // 10, width // 10:-width // 10]
    lit_fraction = float(np.mean(center.mean(axis=2) > 15))
    if output_dir is not None:
        from PIL import Image
        output_dir.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgb).save(output_dir / f"viewport-{number}.png")
    require(lit_fraction > 0.10, f"Dark Unreal viewport at waypoint {number} ({lit_fraction:.1%} lit)")
    return lit_fraction


def run(env, scenario, route, result, frames, trajectory, view_output=None):
    agent = scenario["agents"][0]
    sonar = next(s["configuration"] for s in agent["sensors"]
                 if s["sensor_type"] == "ImagingSonar")
    tick_rate = scenario["ticks_per_sec"]
    start = np.asarray(agent["location"])
    require(np.allclose(start, route[0]["position_m"]), "Spawn and first waypoint disagree")
    previous_target = start
    for number, checkpoint in enumerate(route, start=1):
        target = np.asarray(checkpoint["position_m"], dtype=float)
        yaw = checkpoint["wall_yaw_deg"]
        command = np.array([*target, 0, 0, yaw], dtype=np.float32)
        # 20 seconds settling time plus 3 s/m on a longer segment.
        timeout = math.ceil((20 + 3 * np.linalg.norm(target - previous_target)) * tick_rate)
        settled = 0
        print(f"Waypoint {number}/{len(route)}: {target.tolist()}, heading {yaw:.1f}", flush=True)
        for _ in range(timeout):
            state = env.step(command)
            pose = state["PoseSensor"]
            position = pose[:3, 3].astype(float)
            require(np.isfinite(pose).all(), "Non-finite vehicle pose")
            if not trajectory:
                require(np.linalg.norm(position - start) < 1, f"AUV spawned at {position}")
            trajectory.append(position.tolist())
            result["ticks"] += 1
            if bool(state["CollisionSensor"][0]):
                result["collision_ticks"] += 1
                raise RuntimeError(f"Collision on the way to waypoint {number} at {position}")
            ceiling = float(state["CeilingRange"][0])
            floor = float(state["FloorRange"][0])
            require(ceiling > 0 and floor > 0, f"Missing ceiling or floor at {position}")
            result["enclosed_ticks"] += 1
            error = float(np.linalg.norm(position - target))
            heading = math.degrees(math.atan2(pose[1, 0], pose[0, 0]))
            yaw_error = abs((heading - yaw + 180) % 360 - 180)
            upright = pose[2, 2] > math.cos(math.radians(2.0))
            if error <= 0.23 and yaw_error <= 2.0 and upright:
                settled += 1
            else:
                settled = 0
            if settled >= tick_rate // 2 and "ImagingSonar" in state:
                break
        else:
            raise RuntimeError(f"Timeout at waypoint {number}: position error {error:.2f} m, "
                               f"heading error {yaw_error:.2f} degrees")

        image = state["ImagingSonar"].copy()
        frames.append(image)
        ray = float(state["WallRange"][0])
        echo = central_echo_range(image, sonar)
        expected = checkpoint["wall_range_m"]
        sample = {
            "name": checkpoint["name"], "position_m": position.tolist(), "time_s": float(state["t"]),
            "waypoint_error_m": error, "wall_yaw_deg": yaw, "source_wall_m": expected,
            "unreal_wall_m": ray, "sonar_wall_m": echo,
            "ceiling_m": ceiling, "floor_m": floor,
            "source_ceiling_m": checkpoint["ceiling_m"], "source_floor_m": checkpoint["floor_m"],
            "sonar_nonzero_bins": int(np.count_nonzero(image > 1e-7)),
        }
        result["checkpoints"].append(sample)
        if "ViewportCapture" in state:
            sample["viewport_lit_fraction"] = check_view(state["ViewportCapture"], number, view_output)
        print(f"  source {expected:.2f} m, runtime ray {ray:.2f} m, imaging sonar {echo:.2f} m"
              f", ceiling {ceiling:.2f} m, floor {floor:.2f} m", flush=True)
        require(sonar["RangeMin"] < ray < sonar["RangeMax"],
                f"Missing in-range wall in forward collision trace at waypoint {number}")
        # Tolerances account for the actual pose offset, wall slope and finite
        # angular beam width as well as the 10 cm occupancy octree resolution.
        require(abs(ray - expected) <= max(0.55, 0.10 * expected),
                f"Unreal wall disagrees with source STL at waypoint {number}")
        require(abs(echo - ray) <= max(0.5, 0.12 * ray),
                f"Dominant imaging echo disagrees with forward ray at waypoint {number}")
        for direction, value in (("ceiling_m", ceiling), ("floor_m", floor)):
            require(abs(value - checkpoint[direction]) <= max(0.65, 0.12 * checkpoint[direction]),
                    f"{direction} disagrees with source STL at waypoint {number}")
        previous_target = target

    stations = {s["name"]: s for s in result["checkpoints"]}
    center = stations["Middle passage"]["sonar_wall_m"]
    near = stations["Wall approach"]["sonar_wall_m"]
    back = stations["Return to middle"]["sonar_wall_m"]
    result["probe_echo_shift_m"] = center - near
    result["probe_echo_recovery_m"] = back - near
    # The vehicle moves 1.5 m directly along the central sonar beam and back.
    require(abs(center - near - 1.5) < 0.5 and abs(back - near - 1.5) < 0.5,
            f"Wall did not approach and recede by 1.5 m: {center:.2f}, {near:.2f}, {back:.2f} m")

    endpoints = np.asarray([trajectory[0], trajectory[-1]])
    displacement = float(np.linalg.norm(endpoints[1] - endpoints[0]))
    result["displacement_m"] = displacement
    result["path_length_m"] = float(np.linalg.norm(np.diff(trajectory, axis=0), axis=1).sum())
    required = float(np.linalg.norm(np.asarray(route[-1]["position_m"]) - start))
    require(required > 1 and displacement >= required - 0.5, "Insufficient measured AUV travel")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="Save JSON, measured trajectory and sonar arrays")
    parser.add_argument("--viewport", action="store_true", help="Display the simulator window")
    parser.add_argument("--check-view", action="store_true",
                        help="Check the offscreen game viewport at each waypoint and save PNGs with --output-dir")
    args = parser.parse_args()
    if args.check_view and args.viewport:
        parser.error("--check-view requires a fixed-size offscreen framebuffer")
    scenario = holoocean.packagemanager.get_scenario(SCENARIO.stem)
    require(scenario == json.loads(SCENARIO.read_text(encoding="utf-8")),
            "The installed cave scenario differs from this checkout's acceptance configuration")
    route = json.loads(ROUTE.read_text(encoding="utf-8"))["checkpoints"]
    result = {"world": scenario["world"], "passed": False, "ticks": 0, "enclosed_ticks": 0, "collision_ticks": 0,
              "checkpoints": []}
    frames, trajectory = [], []
    launch = {"scenario_name": SCENARIO.stem, "show_viewport": args.viewport}
    if args.check_view:
        width, height = scenario["window_width"], scenario["window_height"]
        scenario["agents"][0]["sensors"].append({
            "sensor_type": "ViewportCapture", "socket": "COM",
            "configuration": {"CaptureWidth": width, "CaptureHeight": height},
        })
        launch = {"scenario_cfg": scenario, "show_viewport": False}
    try:
        with holoocean.make(**launch) as env:
            run(env, scenario, route, result, frames, trajectory, view_output=args.output_dir)
        result["passed"] = True
    except Exception as exc:
        result["failure"] = str(exc)
        raise
    finally:
        if args.output_dir is not None:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            (args.output_dir / "acceptance.json").write_text(
                json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            np.savez_compressed(args.output_dir / "measurements.npz",
                                trajectory_m=np.asarray(trajectory), imaging_sonar=np.asarray(frames))
    print(f"PASS: {len(frames)} wall checks, {result['displacement_m']:.2f} m displacement, "
          f"{result['collision_ticks']} collision ticks.", flush=True)


if __name__ == "__main__":
    main()
