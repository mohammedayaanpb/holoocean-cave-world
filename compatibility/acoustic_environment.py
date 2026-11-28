"""Check active sonar, paired communications, and water-property sampling in CaveWorld."""

import argparse
import copy
import json
from pathlib import Path
import sys

import holoocean
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_cave import central_echo_range


SCENARIO = "UuvCaveHeadlights-HoveringImagingSonar"
SONARS = ("SidescanSonar", "ProfilingSonar", "ImagingSonar", "SinglebeamSonar")
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "results" / "acoustic_environment.json"


def sensor(kind, **kwargs):
    return {"sensor_type": kind, "socket": "COM", **kwargs}


def scenario():
    config = holoocean.packagemanager.get_scenario(SCENARIO)
    config.pop("flashlight", None)
    return config


def rounded(values):
    return np.round(np.asarray(values, dtype=float), 5).tolist()


def sonar_trial(kind):
    config = scenario()
    agent = config["agents"][0]
    downward = kind == "SidescanSonar"
    params = dict(RangeBins=192, RangeMin=0.3, RangeMax=12, InitOctreeRange=3,
                  AddSigma=0, MultSigma=0, UseApprox=False, ShowWarning=False)
    if kind == "SinglebeamSonar":
        params.update(OpeningAngle=8, RangeSigma=0)
    else:
        params.update(Azimuth=140 if downward else 70, Elevation=4, AzimuthBins=96)
        if not downward:
            params.update(MultiPath=False, RangeSigma=0)
    agent["sensors"] = [
        sensor(kind, Hz=5, rotation=[0, 90 if downward else 0, 0], configuration=params),
        sensor("RangeFinderSensor", configuration={"LaserAngle": -90 if downward else 0,
                                                   "LaserMaxDistance": 18}),
        sensor("PoseSensor"), sensor("CollisionSensor"),
    ]
    records = []
    collision_ticks = 0
    with holoocean.make(scenario_cfg=config, show_viewport=False, frames_per_sec=False) as env:
        command = np.array([*agent["location"], *agent["rotation"]], dtype=np.float32)
        for approach in (False, True):
            if approach:
                command[2 if downward else 1] += -1 if downward else 1
            frames = []
            ranges = []
            for i in range(155):
                state = env.step(command)
                collision_ticks += int(state["CollisionSensor"][0])
                if i >= 91 and kind in state:
                    frames.append(state[kind].copy())
                    ranges.append(float(state["RangeFinderSensor"][0]))
            frame = np.median(frames, axis=0)
            if downward:
                # HoloOcean packs each swath into half a line, with near ranges
                # in the centre and increasing slant ranges towards either end.
                half = len(frame) // 2
                swaths = (frame[:half][::-1], frame[half:])
                first_bin = [np.flatnonzero(swath > 1e-7) for swath in swaths]
                echoes = [0.3 + (hits[0]+0.5) * 11.7/half if len(hits) else None
                          for hits in first_bin]
            elif kind == "SinglebeamSonar":
                echoes = [0.3 + (np.argmax(np.convolve(frame, [1, 1, 1], "same"))+0.5)*11.7/192]
            else:
                echoes = [central_echo_range(frame, params)]
            records.append({
                "pose_m": rounded(state["PoseSensor"][:3, 3]), "frame_shape": list(frame.shape),
                "settled_frames": len(frames), "finite": bool(np.isfinite(frames).all()),
                "positive_bins": int(np.count_nonzero(frame > 1e-7)),
                "reference_ray_m": round(float(np.median(ranges)), 4), "echo_m": echoes,
            })
    first, last = records
    ray_shift = first["reference_ray_m"] - last["reference_ray_m"]
    all_returns = all(all(x is not None for x in record["echo_m"]) for record in records)
    shifts = [a-b for a,b in zip(first["echo_m"],last["echo_m"])] if all_returns else []
    passed = (collision_ticks == 0 and all(r["finite"] and r["positive_bins"] > 0 for r in records)
              and ray_shift > .6 and bool(shifts) and all(abs(s-ray_shift) < .5 for s in shifts))
    if not downward:
        passed = passed and all(abs(r["echo_m"][0]-r["reference_ray_m"]) < .5 for r in records)
    return {"passed": bool(passed), "stations": records, "ray_shift_m": rounded(ray_shift),
            "echo_shift_m": rounded(shifts), "collision_ticks": collision_ticks,
            "measure": "first nonzero slant range in each swath" if downward else "dominant near-axis echo"}


def comms_trial():
    config = scenario()
    config.pop("main_agent", None)
    agents = [copy.deepcopy(config["agents"][0]) for _ in range(2)]
    config["agents"] = agents
    for idx, agent in enumerate(agents):
        agent.update(agent_name=f"auv{idx}", location=[-10 + 2*idx, -55, -29.5],
                     rotation=[0, 0, 180*idx])
        agent["sensors"] = [
            sensor("PoseSensor"),
            sensor("AcousticBeaconSensor", configuration={"id": idx, "CheckVisible": True, "MaxDistance": 8}),
            sensor("OpticalModemSensor", configuration={"id": idx, "MaxDistance": 8, "LaserAngle": 35}),
        ]
    cmd = [[*a["location"], *a["rotation"]] for a in agents]
    records = []
    with holoocean.make(scenario_cfg=config, show_viewport=False, frames_per_sec=False) as env:
        def tick():
            for i, agent in enumerate(agents):
                env.act(agent["agent_name"], cmd[i])
            return env.tick()

        for aligned in (True, False):
            cmd[1][-1] = 180 if aligned else 90
            for _ in range(140):
                state = tick()
            actual_poses = [state[a["agent_name"]]["PoseSensor"] for a in agents]
            separation = np.linalg.norm(actual_poses[0][:3,3] - actual_poses[1][:3,3])
            headings = [np.degrees(np.arctan2(p[1,0], p[0,0])) for p in actual_poses]
            for sender, receiver in ((0,1), (1,0)):
                payload = f"cave-{sender}-{receiver}-aligned-{aligned}"
                env.send_acoustic_message(sender, receiver, "OWAY", payload)
                env.send_optical_message(sender, receiver, payload)
                acoustic_ok = optical_ok = False
                for _ in range(12):
                    receive = tick()[f"auv{receiver}"]
                    acoustic_ok |= receive.get("AcousticBeaconSensor") == ["OWAY", sender, payload]
                    optical_ok |= receive.get("OpticalModemSensor") == payload
                records.append(dict(aligned=aligned, headings_deg=rounded(headings),
                                    separation_m=rounded(separation), sender=sender, receiver=receiver,
                                    expected_payload=payload, acoustic_delivered=acoustic_ok,
                                    optical_delivered=optical_ok))
    acoustic_pass = all(r["acoustic_delivered"] for r in records)
    optical_pass = all(r["aligned"] == r["optical_delivered"] for r in records)
    return {"passed": acoustic_pass and optical_pass, "AcousticBeaconSensor": {"passed": acoustic_pass},
            "OpticalModemSensor": {"passed": optical_pass},
            "trials": records}


def bst_trial():
    config = scenario()
    agent = config["agents"][0]
    agent["sensors"] = [sensor("BSTSensor"), sensor("PoseSensor")]
    records = []
    with holoocean.make(scenario_cfg=config, show_viewport=False, frames_per_sec=False) as env:
        cmd = [*agent["location"], *agent["rotation"]]
        for descend in (False, True):
            if descend:
                cmd[2] -= 2
            for _ in range(160):
                state = env.step(cmd)
            sample = state["BSTSensor"]
            depth = float(-state["PoseSensor"][2,3])
            # Independently evaluate two documented default profiles at the measured depth.
            factor = 1 / (1 + np.exp(-(depth - 100)/20))
            records.append(dict(depth_m=depth, bst=rounded(sample), expected_psu=33+1.5*factor,
                                expected_temperature_c=23-19*factor))
        env.set_temperature_function("auv0", lambda location: 16.25)
        custom = float(env.step(cmd)["BSTSensor"][2])
    passed = (records[1]["depth_m"] - records[0]["depth_m"] > 1.8 and
              records[0]["bst"][0] != records[1]["bst"][0] and
              all(abs(r["bst"][1]-r["expected_psu"]) < .003 and
                  abs(r["bst"][2]-r["expected_temperature_c"]) < .003 for r in records)
              and abs(custom - 16.25) < 1e-4)
    return {"passed": bool(passed), "stations": records, "custom_temperature_c": custom}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", help="Sonar class names, comms or bst; defaults to all")
    parser.add_argument("--output", type=Path, help="JSON path. A full run defaults to results/acoustic_environment.json.")
    args = parser.parse_args()
    all_cases = [*SONARS, "comms", "bst"]
    cases = args.cases or all_cases
    unknown = set(cases) - set(all_cases)
    if unknown:
        parser.error(f"Unknown case(s) {', '.join(sorted(unknown))}")
    output = args.output
    if output is None and set(cases) == set(all_cases):
        output = DEFAULT_OUTPUT
    report = {"package": "CaveWorld", "scenario": SCENARIO, "client_version": holoocean.__version__,
              "results": {}}
    for name in cases:
        if name in SONARS:
            result = sonar_trial(name)
        elif name == "comms":
            result = comms_trial()
        else:
            result = bst_trial()
        report["results"][name] = result
        print(name, json.dumps(result, allow_nan=False), flush=True)
    report["passed"] = all(item["passed"] for item in report["results"].values())
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
