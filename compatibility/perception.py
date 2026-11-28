"""Compare cave camera and lidar outputs with a co-located collision ray."""

import argparse
from inspect import signature
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import holoocean
import numpy as np


ONBOARD = ("RGBCamera", "CameraSensor", "DepthCamera", "SemanticSegmentationCamera")
LIDARS = ("RaycastLidar", "RaycastSemanticLidar")
CAMERAS = ("RGBCamera", "CameraSensor", "ViewportCapture")
WORLD = "UuvCaveHeadlights-HoveringImagingSonar"


def scenario():
    cfg = holoocean.packagemanager.get_scenario(WORLD)
    agent = cfg["agents"][0]
    mount = {"socket": "COM", "location": [0.46, 0, 0.03]}
    cameras = {"CaptureWidth": 160, "CaptureHeight": 120}
    lidar = {"Channels": 9, "Range": 20, "PointsPerSecond": 5400, "RotationFrequency": 10,
             "LowerFovLimit": -12, "UpperFovLimit": 12, "HorizontalFov": 120,
             "DropOffGenRate": 0, "DropOffAtZeroIntensity": 0, "NoiseStdDev": 0}
    agent["sensors"] = [
        {"sensor_type": "PoseSensor", "socket": "COM"},
        {"sensor_type": "RangeFinderSensor", **mount,
         "configuration": {"LaserAngle": 0, "LaserMaxDistance": 20}},
        {"sensor_type": "ViewportCapture", "socket": "COM",
         "configuration": {"CaptureWidth": cfg["window_width"], "CaptureHeight": cfg["window_height"]}},
    ]
    agent["sensors"].extend({"sensor_type": name, **mount, "configuration": cameras.copy()}
                            for name in ONBOARD)
    agent["sensors"].extend({"sensor_type": name, **mount, "Hz": 10, "configuration": lidar.copy()}
                            for name in LIDARS)
    return cfg


def summarize(state, clouds):
    result = {"time_s": float(state["t"]), "position_m": state["PoseSensor"][:3, 3].tolist(),
              "wall_ray_m": float(state["RangeFinderSensor"][0])}
    for name in CAMERAS:
        pixels = state[name][:, :, :3]
        height, width = pixels.shape[:2]
        roi = pixels[height//10:height-height//10, width//10:width-width//10].mean(axis=2)
        result[name] = {"central_mean": float(roi.mean()), "central_std": float(roi.std()),
                        "central_lit_fraction": float((roi > 15).mean())}
    depth = state["DepthCamera"]["depth"]
    cy, cx = np.array(depth.shape) // 2
    result["DepthCamera"] = {"center_3x3_m": float(np.median(depth[cy-1:cy+2, cx-1:cx+2])),
                             "finite_fraction": float(np.isfinite(depth).mean())}
    colors, counts = np.unique(state["SemanticSegmentationCamera"][:, :, :3].reshape(-1, 3),
                               axis=0, return_counts=True)
    result["SemanticSegmentationCamera"] = {
        "distinct_bgr": len(colors), "most_common_bgr": colors[counts.argmax()].tolist(),
        "most_common_fraction": float(counts.max()/counts.sum())}
    for name in LIDARS:
        width = 7 if name == "RaycastSemanticLidar" else 5
        points = np.concatenate(clouds[name]) if clouds[name] else np.empty((0, width))
        length = np.linalg.norm(points[:, :3], axis=1)
        near_axis = points[:, 0] > length * np.cos(np.deg2rad(2.5))
        result[name] = {"nonempty_frames": len(clouds[name]), "pooled_points": len(points),
                        "points_within_2_5_deg": int(near_axis.sum()),
                        "near_axis_m": float(np.median(length[near_axis])) if near_axis.any() else None}
        if name == "RaycastSemanticLidar":
            result[name]["near_axis_labels"] = np.unique(points[near_axis, 6]).astype(int).tolist()
            result[name]["near_axis_object_ids"] = np.unique(points[near_axis, 5]).astype(int).tolist()
    return result


def sample(env, target, ticks):
    clouds = {name: [] for name in LIDARS}
    for i in range(ticks):
        state = env.step(np.asarray(target, dtype=np.float32))
        if i >= ticks - 10:
            for name in LIDARS:
                if name in state and len(state[name]):
                    clouds[name].append(state[name].copy())
    return summarize(state, clouds)


def check(samples, tagged):
    far, near, dark = (samples[key] for key in ("far_lit", "near_lit", "near_dark"))
    if far["wall_ray_m"] - near["wall_ray_m"] < 0.7:
        raise RuntimeError("The measured approach was too small to test wall tracking.")
    results = {}
    for name in CAMERAS:
        lit = near[name]
        works = lit["central_std"] > 5 and lit["central_mean"] > dark[name]["central_mean"] + 5
        results[name] = "passed" if works else "no_verified_light_response"
    for name in ("DepthCamera", *LIDARS):
        key = "center_3x3_m" if name == "DepthCamera" else "near_axis_m"
        works = all(s[name][key] is not None and abs(s[name][key] - s["wall_ray_m"]) < 0.35
                    for s in (far, near, dark))
        results[name] = "passed_geometry" if works else "range_disagrees"
    labels = set(near["RaycastSemanticLidar"]["near_axis_labels"])
    if results["RaycastSemanticLidar"] == "passed_geometry" and not labels.intersection({6, 17, 53}):
        results["RaycastSemanticLidar"] = "passed_geometry_no_cave_class"
        if tagged["RaycastSemanticLidar"]["near_axis_labels"] == [17]:
            results["RaycastSemanticLidar"] += "_rock_stencil_verified"
    base = near["SemanticSegmentationCamera"]
    control = tagged["SemanticSegmentationCamera"]
    if base["distinct_bgr"] == 1 and base["most_common_bgr"] == [0, 0, 0]:
        results["SemanticSegmentationCamera"] = "unlabeled_cave"
        if control["most_common_bgr"] == [9, 115, 153] and control["most_common_fraction"] > 0.9:
            results["SemanticSegmentationCamera"] += "_rock_stencil_verified"
    else:
        results["SemanticSegmentationCamera"] = "inspect_wall_color"
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor-depth-control", type=Path, metavar="UnrealEditor.exe",
                        help="Use uncooked project materials and a transient labeled rock for a depth control")
    parser.add_argument("--repo", type=Path, help="HoloOcean source checkout for the editor control")
    parser.add_argument("--output", type=Path, help="Write this run to a separate JSON result")
    args = parser.parse_args()
    editor = args.editor_depth_control
    if editor is not None and not editor.is_file():
        parser.error(f"Unreal Editor executable does not exist: {editor}")
    project = args.repo.resolve() / "engine/Holodeck.uproject" if args.repo else None
    if editor and (project is None or not project.is_file()):
        parser.error("--editor-depth-control requires --repo pointing to the matching HoloOcean checkout")
    cfg = scenario()
    start = [*cfg["agents"][0]["location"], 0, 0, 90]
    closer = start.copy()
    closer[1] += 1
    launch_process = subprocess.Popen
    with tempfile.TemporaryDirectory() as temp:
        log = Path(temp) / "perception-unreal.log"
        # Experiment only: target the one cave mesh component in process
        # memory to test labels without changing the saved map or package.
        component = ("/Game/CaveWorld/UuvCaveHeadlights.UuvCaveHeadlights:"
                     "PersistentLevel.StaticMeshActor_0.StaticMeshComponent0")
        # make() reloads the map during startup. Execute on the replacement
        # level after the reset, then refresh the render state in this run.
        after_reset = "defer " * 20
        stencil_setup = ",".join(after_reset + command for command in (
            f"set {component} bRenderCustomDepth True",
            f"set {component} CustomDepthStencilValue 17",
            "Reattach.Components class=StaticMeshComponent",
        ))
        tag_rock = editor is not None

        def launch(cmd, **kwargs):
            if isinstance(cmd, list) and Path(cmd[0]).name.lower() == "holodeck.exe":
                cmd = [arg for arg in cmd if not arg.startswith("-LOG=")]
                if editor is not None:
                    cmd = [str(editor), str(project), "/Game/CaveWorld/UuvCaveHeadlights",
                           "-game", "-nop4", "-NoSplash", *cmd[2:]]
                cmd += ["-nosound", "-unattended", f"-abslog={log}"]
                if tag_rock:
                    # UE's parser requires quotes immediately after the equals sign.
                    cmd = subprocess.list2cmdline(cmd) + f' -ExecCmds="{stencil_setup}"'
            return launch_process(cmd, **kwargs)

        with patch("subprocess.Popen", launch):
            with holoocean.make(scenario_cfg=cfg, show_viewport=False, frames_per_sec=False) as env:
                samples = {"far_lit": sample(env, start, 45), "near_lit": sample(env, closer, 100)}
                for lamp in cfg["flashlight"]:
                    if "agent_tag" in signature(env.turn_off_flashlight).parameters:
                        env.turn_off_flashlight(lamp.get("agent_tag", cfg["main_agent"]), lamp["flashlight_name"])
                    else:
                        env.turn_off_flashlight(lamp["flashlight_name"])
                samples["near_dark"] = sample(env, closer, 50)
            errors = [line.split("]", 2)[-1].strip() for line in log.read_text(errors="replace").splitlines()
                      if "DepthEffectMaterial" in line or ("GTMaterial" in line and "Warning" in line)]
            if editor is None:
                log = Path(temp) / "stencil-control.log"
                tag_rock = True
                with holoocean.make(scenario_cfg=cfg, show_viewport=False, frames_per_sec=False) as env:
                    tagged = sample(env, start, 45)
            else:
                tagged = samples["far_lit"]
    result = {"holoocean": holoocean.__version__, "scenario": WORLD, "mount_m": [0.46, 0, 0.03],
              "status": check(samples, tagged), "samples": samples,
              "transient_rock_stencil_control": tagged, "shader_messages": sorted(set(errors))}
    out = Path(__file__).parent / "results" / "perception.json"
    if editor is not None:
        # Record this control independently of installed-package results.
        result["runtime"] = "Unreal Editor standalone with uncooked materials and transient Rock stencil"
        result["status"] = {"DepthCamera": result["status"]["DepthCamera"]}
        del result["transient_rock_stencil_control"]
        out = out.with_name("perception-editor-depth.json")
    if args.output:
        out = args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(result["status"], indent=2))


if __name__ == "__main__":
    main()
