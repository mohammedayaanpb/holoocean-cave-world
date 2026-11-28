"""Replay selected unmodified BYU pytest cases with the matching installed cave and client."""

import argparse
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import holoocean
import numpy as np
import pytest


HERE = Path(__file__).resolve().parent
SOURCES = {
    "v2.3.0": "49e70552dfd97273b7dfbe755fbe65d7738b24b7",
    "v2.4.0": "99fc3d79b2972bee7af76393d249865673c03398",
}
SCENARIO = "UuvCaveHeadlights-HoveringImagingSonar"
STATION = [0, -55, -38.5]

# Several upstream indirect parameterizations ignore request.param. Select the case
# matching the type really instantiated by those fixtures, without counting repeats.
SUITES = {
    "agents/test_hovering": ["test_thruster_dynamics", "test_manual_dynamics"],
    "agents/test_blueROV2": ["test_thruster_dynamics", "test_manual_dynamics"],
    "agents/test_torpedo": ["test_manual_dynamics", "test_fin_dynamics"],
    "agents/test_couguv": ["test_manual_dynamics", "test_fin_dynamics"],
    "agents/test_surface_vessel": ["test_buoyancy_from_sunk", "test_buoyancy_from_drop"],
    "sensors/test_acoustic_beacon": ["test_sending[HoveringAUV]"],
    "sensors/test_optical_modem_sensor": ["test_transmittable[TurtleAgent]"],
    "sensors/test_rates": ["test_rates"],
    "sensors/test_dvl_sensor": ["test_dvl_noise"],
    "sensors/test_pose_sensor": ["test_pose_sensor_straight[TurtleAgent]"],
    "sensors/test_depth_sensor": ["test_depth_sensor_noise[UavAgent]"],
    "sensors/test_imu_sensor": [
        "test_imu_noise_accel",
        "test_imu_noise_angvel",
        "test_imu_noise_returnbias",
        "test_imu_noise_bias_accel",
        "test_imu_noise_bias_angvel",
    ],
    "sensors/test_magnetometer_sensor": ["test_setting_vector", "test_random"],
    "sensors/test_range_finder_sensor": ["test_range_finder_sensor_no_hit[SphereAgent]"],
    "sensors/test_sonar_sensor": ["test_blank[HoveringAUV]"],
    "scenarios/test_rotations": ["test_actor_rotation", "test_sensor_rotation"],
}


class Outcomes:
    def __init__(self):
        self.tests = {}

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or not report.passed:
            result = {"outcome": report.outcome, "phase": report.when}
            if not report.passed:
                result["detail"] = str(report.longrepr)
            self.tests[report.nodeid] = result


def suite_nodes(tag):
    suites = dict(SUITES)
    if tag == "v2.4.0":
        suites["sensors/test_octree_sonar_sensor"] = suites.pop("sensors/test_sonar_sensor")
        suites["scenarios/test_currents"] = ["test_currents_underwater"]
    return [f"tests/{module}.py::{name}" for module, names in suites.items() for name in names]


def replay(output, tag, repo):
    if "v" + holoocean.__version__ != tag:
        raise ValueError(f"{tag} tests requested with HoloOcean {holoocean.__version__} imported")
    cave = holoocean.packagemanager.get_scenario(SCENARIO)
    lookup = holoocean.packagemanager.get_binary_path_for_package
    binary = lookup(cave["package_name"])
    environment = holoocean.environments.HoloOceanEnvironment
    outcomes = Outcomes()
    launches = []

    def binary_for_package(package):
        return binary if package == "TestWorlds" else lookup(package)

    def cave_environment(*, scenario, **kwargs):
        assert scenario["world"] == "TestWorld" and kwargs["binary_path"] == binary
        cfg = deepcopy(scenario)
        for key in ["world", "package_name", "env_min", "env_max", "octree_min", "octree_max"]:
            cfg[key] = cave[key]
        agents = cfg["agents"]
        original = [a["location"] for a in agents]
        # Buoyancy tests reset to specific surface coordinates. The blank sonar
        # case deliberately starts far from geometry. Retain their source positions.
        preserve = agents[0]["agent_type"] == "SurfaceVessel" or any(
            s["sensor_type"] == "ImagingSonar" for s in agents[0]["sensors"]
        )
        if not preserve:
            for agent, position in zip(agents, original):
                agent["location"] = [
                    v - base + dest for v, base, dest in zip(position, original[0], STATION)
                ]
        env = environment(scenario=cfg, **{**kwargs, "verbose": False, "frames_per_sec": False})
        launches.append(
            {
                "fixture": cfg["name"],
                "agent_types": [a["agent_type"] for a in agents],
                "original_spawns_m": original,
                "spawns_m": [a["location"] for a in agents],
                "process_map_argument": env._world_process.args[1],
            }
        )
        return env

    nodes = suite_nodes(tag)
    np.random.seed(20261127)
    with TemporaryDirectory() as folder:
        archive = Path(folder) / "tests.zip"
        paths = ["client/tests", "client/pytest.ini"]
        if tag == "v2.4.0" and os.name == "nt":
            # This session-wide Linux CI hook unconditionally imports fcntl. The
            # actual test modules, assertions, and per-directory fixtures remain intact.
            paths.append(":(exclude)client/tests/conftest.py")
        subprocess.run(
            ["git", "archive", SOURCES[tag], "--format=zip", "-o", str(archive), *paths],
            cwd=repo,
            check=True,
        )
        with ZipFile(archive) as bundle:
            bundle.extractall(folder)
        client = Path(folder) / "client"
        cwd = Path.cwd()
        try:
            os.chdir(client)
            sys.path.insert(0, str(client))
            with (
                patch.object(
                    holoocean.packagemanager, "get_binary_path_for_package", binary_for_package
                ),
                patch.object(holoocean.environments, "HoloOceanEnvironment", cave_environment),
                patch.dict(os.environ, {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}),
            ):
                code = pytest.main(
                    ["-q", "-p", "no:cacheprovider", "--tb=short", *nodes], plugins=[outcomes]
                )
        finally:
            os.chdir(cwd)
            sys.path.remove(str(client))
    result = {
        "upstream": "https://github.com/byu-holoocean/HoloOcean",
        "tag": tag,
        "source_commit": SOURCES[tag],
        "client_version": holoocean.__version__,
        "pytest_version": pytest.__version__,
        "scenario": SCENARIO,
        "binary": holoocean.packagemanager.get_package_config_for_scenario(cave)["path"],
        "numpy_seed": 20261127,
        "adaptations": "TestWorlds binary and TestWorld map redirected to installed CaveWorld/UuvCaveHeadlights. Cave world bounds and octree sizes used. First fixture spawn translated to cave station, preserving relative offsets, except surface buoyancy and far-field sonar. Real-time frame limit and engine console output disabled. Original agents, sensors, commands and assertions preserved.",
        "pytest_exit_code": int(code),
        "launched_fixtures": launches,
        "summary": dict(Counter(v["outcome"] for v in outcomes.tests.values())),
        "tests": outcomes.tests,
    }
    if tag == "v2.4.0":
        result["windows_linux_ci_gpu_guard_omitted"] = os.name == "nt"
        result["scene_specific_tests_excluded"] = {
            "world": "RaycastSonarTestWorld",
            "reason": "These eight reference arrays depend on the surfaces and trajectory of the upstream sonar test map.",
            "modules_and_functions": {
                "sensors/test_imaging_sonar.py": ["test_gpu_sonar", "test_raycast_sonar"],
                "sensors/test_sidescan_sonar.py": ["test_gpu_sonar", "test_raycast_sonar"],
                "sensors/test_singlebeam_sonar.py": ["test_gpu_sonar", "test_raycast_sonar"],
                "sensors/test_profiling_sonar.py": ["test_profiling_raycast", "test_profiling_gpu"],
            },
        }
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", choices=SOURCES, default="v2.3.0")
    parser.add_argument(
        "--repo", type=Path, required=True, help="HoloOcean Git checkout containing the pinned test commit"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    default_name = "upstream_replay.json" if args.tag == "v2.3.0" else "upstream_replay_240.json"
    output = args.output or HERE / "results" / default_name
    raise SystemExit(replay(output.resolve(), args.tag, args.repo.resolve()))
