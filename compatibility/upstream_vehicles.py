"""Check the official 2.4 spawn table and ground vehicle physics in the imported cave map."""

import argparse
import ast
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

import holoocean
import numpy as np

from upstream_editor import CAVE, official_editor


@contextmanager
def capture_sim_log(log):
    launch = subprocess.Popen
    commands = "getall HolodeckGameModeBP_C AgentBpMap SHOWDEFAULTS,get HolodeckGameModeBP_C AgentBpMap"

    def start(args, **kwargs):
        if isinstance(args, list) and Path(args[0]).name.lower() == "unrealeditor.exe":
            args = [*args, f"-abslog={log}", f"-ExecCmds={commands}", "-nullrhi", "-nocrashreports"]
        return launch(args, **kwargs)

    with patch("subprocess.Popen", start):
        yield


def motion_trial(vehicle, spawn, drive, ticks, platform, log):
    cfg = json.loads((CAVE / "UuvCave-HoveringImagingSonar.json").read_text())
    cfg.pop("flashlight", None)
    cfg["agents"][0].update(agent_type=vehicle, control_scheme=0, location=spawn, rotation=[0, 0, 0],
                            sensors=[{"sensor_type": "LocationSensor"}])
    samples = {}
    with capture_sim_log(log), holoocean.make(scenario_cfg=cfg, show_viewport=False, frames_per_sec=False) as env:
        for label, action in (("neutral", [0] * len(drive)), ("command", drive)):
            state = env.reset()
            if platform:
                # Place a level, immovable support in dry air, clear of the cave mesh. Vehicles
                # settle under gravity before positions are recorded. Props vanish on reset.
                env.spawn_prop("box", location=[-9, -55, 5], scale=[80, 12, 1], sim_physics=False)
                state = env.tick(num_ticks=60)
            start = state["LocationSensor"].astype(float).copy()
            path = [start]
            for _ in range(ticks):
                state = env.step(np.asarray(action, dtype=np.float32))
                path.append(state["LocationSensor"].astype(float).copy())
            if not np.isfinite(path).all():
                raise RuntimeError(f"{vehicle} produced a non-finite location")
            samples[label] = dict(action=action, start_m=start.tolist(), end_m=path[-1].tolist(),
                                  displacement_m=(path[-1] - start).tolist(),
                                  z_range_m=[float(np.min(np.asarray(path)[:, 2])),
                                             float(np.max(np.asarray(path)[:, 2]))])
    lines = log.read_text(errors="replace").splitlines()
    table = next(line.split(".AgentBpMap = ", 1)[1] for line in lines if "Default__HolodeckGameModeBP_C.AgentBpMap = " in line)
    response = np.subtract(samples["command"]["displacement_m"], samples["neutral"]["displacement_m"])
    result = dict(agent=vehicle, spawn_m=spawn, ticks=ticks, ticks_per_sec=cfg["ticks_per_sec"],
                  platform=(dict(center_m=[-9,-55,5], dimensions_m=[80,12,1], settle_ticks=60) if platform else None),
                  trials=samples, commanded_minus_neutral_m=response.tolist(),
                  collision_warnings=sorted({line.split("Warning:", 1)[-1].strip() for line in lines
                                             if "ComplexAsSimple" in line and vehicle.split('Agent')[0] in line}))
    return result, dict(ast.literal_eval(table))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = dict(client=holoocean.__version__, map="/Game/CaveWorld/UuvCave",
                  source_commit=subprocess.check_output(["git", "-C", str(args.checkout), "rev-parse", "HEAD"], text=True).strip())
    with TemporaryDirectory() as logs, official_editor(args.checkout):
        for key, vehicle, spawn, drive, ticks, platform in (
            ("turtle_cave", "TurtleAgent", [-9, -55, -29.5], [160, 0], 120, False),
            ("turtle_platform", "TurtleAgent", [-9, -55, 7], [160, 0], 90, True),
            ("husky_platform", "HuskyVehicle", [-9, -55, 7], [1000, 1000, 0], 60, True),
        ):
            entry, table = motion_trial(vehicle, spawn, drive, ticks, platform, Path(logs) / f"{key}.log")
            result[key] = entry
            result["agent_bp_map"] = table
            args.output.write_text(json.dumps(result, indent=2) + "\n")
            print(key, entry["commanded_minus_neutral_m"], flush=True)


if __name__ == "__main__":
    main()
