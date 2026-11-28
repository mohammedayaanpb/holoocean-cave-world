"""Check the extra agents in installed CaveWorld, using the Windows HoloOcean environment."""

import argparse
import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid
from unittest.mock import patch

import holoocean
from holoocean.agents import AgentDefinition
from holoocean.exceptions import HoloOceanConfigurationException
from holoocean.sensors import SensorDefinition
import numpy as np


SCENARIO = "UuvCave-HoveringImagingSonar"
OUTPUT = Path(__file__).parent / "results" / "vehicles.json"
REFERENCE_VEHICLES = {"HoveringAUV", "TorpedoAUV", "BlueROV2"}
# Spawn Z, scheme, neutral input, active input, ticks, expected response axis.
TRIALS = {
    "CougUV": (-29.5, 0, [0]*5, [0, 0, 0, 0, 50], 60, 0),
    "SurfaceVessel": (0, 0, [0, 0], [50, 50], 48, 0),
    "TurtleAgent": (-34.2, 0, [0, 0], [100, 0], 25, 0),
    "SphereAgent": (-29.5, 1, [0, 0], [0.035, 0], 35, 0),
    "UavAgent": (40, 0, [0]*4, [0, 0, 0, 250], 24, 2),
    "FixedWing": (40, 1, [-9, -55, 40, 0, 0, 0], [-8, -55, 40, 0, 0, 0], 75, 0),
}


def scenario(agent_type, height, scheme):
    cfg = holoocean.packagemanager.get_scenario(SCENARIO)
    cfg.pop("flashlight", None)
    cfg["agents"][0].update(agent_type=agent_type, location=[-9, -55, height],
                            rotation=[0, 0, 0], control_scheme=scheme,
                            sensors=[{"sensor_type": "LocationSensor"}])
    return cfg


def measure_vehicle(name, trial):
    height, scheme, neutral, command, ticks, axis = trial
    cfg = scenario(name, height, scheme)
    measurements = []
    with holoocean.make(scenario_cfg=cfg, show_viewport=False, frames_per_sec=False) as env:
        for action in (neutral, command):
            state = env.reset()
            start = np.array(state["LocationSensor"], dtype=float)
            path = [start]
            for _ in range(ticks):
                path.append(env.step(np.array(action, dtype=np.float32))["LocationSensor"].copy())
            if not np.isfinite(path).all():
                raise ValueError(f"{name} produced a non-finite location")
            measurements.append({"start_m": start.tolist(), "end_m": path[-1].tolist(),
                                 "change_m": (path[-1] - start).tolist()})
    response = (np.array(measurements[1]["change_m"]) - measurements[0]["change_m"])[axis]
    return {"status": "control response" if response > .10 else "motion not demonstrated",
            "scheme": scheme, "ticks_per_trial": ticks, "neutral_command": neutral,
            "active_command": command, "neutral": measurements[0], "active": measurements[1],
            "response_axis": "xyz"[axis], "active_minus_neutral_m": float(response)}


def read_spawn_map():
    # Reflection on the game mode in an actual running packaged cave level.
    cfg = scenario("HoveringAUV", -29.5, 1)
    with tempfile.TemporaryDirectory() as directory:
        log = Path(directory) / "registry.log"
        real_popen = subprocess.Popen

        def launch(args, **kwargs):
            args = [x for x in args if not x.startswith("-LOG=")]
            args += ["-unattended", "-nocrashreports", "-abslog=" + str(log),
                     "-ExecCmds=getall HolodeckGameModeBP_C AgentBpMap SHOWDEFAULTS,get HolodeckGameModeBP_C AgentBpMap"]
            return real_popen(args, **kwargs)

        with patch("holoocean.environments.subprocess.Popen", launch):
            with holoocean.make(scenario_cfg=cfg, show_viewport=False, frames_per_sec=False) as env:
                for _ in range(25):
                    env.step([-9, -55, -29.5, 0, 0, 0])
        lines = log.read_text(errors="replace").splitlines()
        for line in lines:
            if "Default__HolodeckGameModeBP_C.AgentBpMap = " in line:
                return dict(ast.literal_eval(line.split(".AgentBpMap = ", 1)[1]))
        messages = [line for line in lines if "AgentBpMap" in line or "LogExec:" in line]
    raise RuntimeError("No packaged spawn map in the Unreal log: " + "\n".join(messages))


def vehicle_evidence(name, directory):
    log = Path(directory) / "vehicle.log"
    real_popen = subprocess.Popen

    def launch(args, **kwargs):
        args = [x for x in args if not x.startswith("-LOG=")]
        return real_popen([*args, "-unattended", "-nocrashreports", "-abslog=" + str(log)], **kwargs)

    with patch("holoocean.environments.subprocess.Popen", launch):
        entry = measure_vehicle(name, TRIALS[name])
        if name == "TurtleAgent":
            entry["clear_midwater_retest"] = measure_vehicle(
                name, (-29.5, 0, [0, 0], [160, 0], 120, 0))
            for line in log.read_text(errors="replace").splitlines():
                if "ComplexAsSimple" in line and "Turtle" in line:
                    entry["unreal_warning"] = line.split("LogPhysics:", 1)[-1].strip()
                    break
        if name == "FixedWing":
            entry["thruster_retest"] = measure_vehicle(
                name, (40, 0, [0]*8, [0, 0, 0, 0, 30, 30, 30, 30], 48, 0))
        return entry


def skeletal_checks():
    result = {}
    for key in ("JointRotationSensor", "PressureSensor", "RelativeSkeletalPositionSensor"):
        try:
            SensorDefinition._sensor_keys_[key](None, "auv0", "HoveringAUV")
        except HoloOceanConfigurationException as exc:
            result[key] = str(exc)
        else:
            raise RuntimeError(f"Expected {key} to reject the unsupported HoveringAUV host")
    return result


def isolated_worker(test):
    # If the parent times a trial out, Windows releases only this worker's game.
    import win32job

    job = win32job.CreateJobObject(None, "CaveFleet-" + uuid.uuid4().hex)
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    real_popen = subprocess.Popen

    def launch(args, **kwargs):
        child = real_popen(args, **kwargs)
        win32job.AssignProcessToJobObject(job, int(child._handle))
        return child

    with patch("holoocean.environments.subprocess.Popen", launch), tempfile.TemporaryDirectory() as directory:
        result = read_spawn_map() if test == "spawn-map" else vehicle_evidence(test, directory)
    print(json.dumps(result, allow_nan=False), flush=True)


def run_worker(name):
    run = subprocess.run([sys.executable, __file__, "--worker", name], capture_output=True,
                         text=True, timeout=90, check=True)
    return json.loads(run.stdout.strip().splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=["spawn-map", *TRIALS])
    args = parser.parse_args()
    if args.worker:
        isolated_worker(args.worker)
        return
    bindings = run_worker("spawn-map")
    report = {"scenario": SCENARIO, "holoocean_version": holoocean.__version__,
              "packaged_AgentBpMap": bindings, "vehicles": {}, "skeletal_preflight": skeletal_checks()}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    for name, cls in AgentDefinition._type_keys.items():
        if name in REFERENCE_VEHICLES:
            continue
        engine_key = cls.agent_type
        if not bindings.get(engine_key):
            status = "null spawn binding" if engine_key in bindings else "missing spawn binding"
            entry = {"status": status, "method": "live packaged game mode reflection"}
        else:
            try:
                entry = run_worker(name)
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
                entry = {"status": "trial failed", "reason": str(exc),
                         "stderr": str(getattr(exc, "stderr", ""))[-2400:]}
        report["vehicles"][name] = dict(engine_key=engine_key, **entry)
        print(name, entry, flush=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=OUTPUT.parent, delete=False, encoding="utf-8") as tmp:
        json.dump(report, tmp, indent=2, allow_nan=False)
        tmp.write("\n")
    Path(tmp.name).replace(OUTPUT)
    if any(entry["status"] == "trial failed" for entry in report["vehicles"].values()):
        raise SystemExit("One or more vehicle trials failed to complete; see " + str(OUTPUT))


if __name__ == "__main__":
    main()
