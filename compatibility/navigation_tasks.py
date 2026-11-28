"""Exercise navigation sensors and task channels on the installed Windows cave."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import holoocean
import numpy as np
from holoocean.sensors import SensorDefinition


HERE = Path(__file__).resolve().parent
SCENARIO = "UuvCaveHeadlights-HoveringImagingSonar"
START = [0, -55, -38.5]
YAW = 90


def sensor(kind, **parameters):
    return {"sensor_type": kind, "socket": "COM", "configuration": parameters}


def scenario(suite, start=START, yaw=YAW, vehicle="HoveringAUV", scheme=1):
    cfg = holoocean.packagemanager.get_scenario(SCENARIO)
    cfg.pop("flashlight", None)
    cfg["agents"][0].update(
        agent_type=vehicle,
        sensors=suite,
        location=start,
        rotation=[0, 0, yaw],
        control_scheme=scheme,
    )
    return cfg


def hold(env, position, yaw, ticks):
    action = np.asarray([*position, 0, 0, yaw], dtype=np.float32)
    return [env.step(action) for _ in range(ticks)]


def values(states, sensor_name):
    return np.array([state[sensor_name] for state in states])


def entry(passed, **measurements):
    return {"passed": bool(passed), **measurements}


def navigation():
    suite = [
        sensor(k)
        for k in (
            "PoseSensor",
            "LocationSensor",
            "OrientationSensor",
            "VelocitySensor",
            "RotationSensor",
            "DepthSensor",
            "IMUSensor",
            "CollisionSensor",
        )
    ]
    suite.extend(
        [
            sensor("MagnetometerSensor", MagneticVector=[1, 0, 0]),
            sensor("DynamicsSensor", UseCOM=False, UseRPY=True),
            sensor("DVLSensor", MaxRange=25, ReturnRange=True),
            sensor("RangeFinderSensor", LaserAngle=0, LaserMaxDistance=25),
            sensor("GPSSensor", Depth=2, DepthSigma=0),
            sensor("AbuseSensor", AccelerationLimit=0.5),
        ]
    )
    with holoocean.make(
        scenario_cfg=scenario(suite), show_viewport=False, frames_per_sec=False
    ) as env:
        initial = hold(env, START, YAW, 35)
        forward = hold(env, [0, -53.5, -38.5], YAW, 95)
        yaw_dive = hold(env, [0, -53.5, -39.3], 45, 120)
        # Use the already verified middle-passage wall for a positive contact control.
        contact = hold(env, [0, -49.8, -38.5], YAW, 185)
    track = initial + forward + yaw_dive
    poses = values(track, "PoseSensor")
    loc = values(track, "LocationSensor")
    orient = values(track, "OrientationSensor")
    rot = values(track, "RotationSensor")
    velocity = values(track, "VelocitySensor")
    dynamics = values(track, "DynamicsSensor")
    max_speed = float(np.linalg.norm(velocity, axis=1).max())
    yaw = np.rad2deg(np.arctan2(poses[:, 1, 0], poses[:, 0, 0]))
    position_error = float(np.max(np.linalg.norm(poses[:, :3, 3] - loc, axis=1)))
    rotation_error = float(np.max(np.abs(poses[:, :3, :3] - orient)))
    range_change = float(initial[-1]["RangeFinderSensor"][0] - forward[-1]["RangeFinderSensor"][0])
    depth_error = float(np.max(np.abs(values(track, "DepthSensor")[:, 0] - loc[:, 2])))
    dyn_vel_error = float(np.max(np.abs(dynamics[:, 3:6] - velocity)))
    # Integral of world-frame velocity compared to measured displacement.
    delta = loc[-1] - loc[0]
    integrated_error = float(np.linalg.norm(velocity[1:].sum(axis=0) / 30 - delta))
    mag = values(track, "MagnetometerSensor")
    mag_error = float(np.max(np.abs(mag - orient[:, 0, :])))
    imu_gyro_peak = float(np.max(np.abs(values(yaw_dive, "IMUSensor")[:, 1, 2])))
    dvl = values(track, "DVLSensor")
    dvl_body_velocity = np.einsum("tji,tj->ti", orient, velocity)
    dvl_error = float(np.max(np.abs(dvl[:, :3] - dvl_body_velocity)))
    beam_min, beam_max = float(dvl[:, 3:].min()), float(dvl[:, 3:].max())
    flags = values(track, "AbuseSensor")
    contact_ticks = int(values(contact, "CollisionSensor").sum())
    cave_fixes = sum("GPSSensor" in state for state in track)
    suite = [sensor("GPSSensor", Depth=2, DepthSigma=0), sensor("PoseSensor")]
    near_surface = [34, 65, -0.75]
    with holoocean.make(
        scenario_cfg=scenario(suite, near_surface, 0), show_viewport=False, frames_per_sec=False
    ) as env:
        shallow = hold(env, near_surface, 0, 35)
    surface_errors = [
        float(np.linalg.norm(s["GPSSensor"] - s["PoseSensor"][:3, 3]))
        for s in shallow
        if "GPSSensor" in s
    ]
    contact_free = int(values(track, "CollisionSensor").sum())
    return {
        "PoseSensor": entry(delta[1] > 1 and delta[2] < -0.5, displacement_m=delta.tolist()),
        "LocationSensor": entry(
            position_error < 0.01 and max_speed > 0.3, max_pose_error_m=position_error
        ),
        "OrientationSensor": entry(
            rotation_error < 0.01 and np.ptp(yaw) > 30, max_pose_matrix_error=rotation_error
        ),
        "RotationSensor": entry(
            np.max(np.abs(rot[:, 2] - yaw)) < 0.1 and np.ptp(yaw) > 30,
            yaw_start_end_deg=[float(yaw[0]), float(yaw[-1])],
        ),
        "VelocitySensor": entry(
            max_speed > 0.3 and integrated_error < 0.15,
            max_m_s=max_speed,
            integrated_displacement_error_m=integrated_error,
        ),
        "DynamicsSensor": entry(
            dyn_vel_error < 0.02 and max_speed > 0.3 and np.isfinite(dynamics).all(),
            sample_shape=list(dynamics.shape[1:]),
            max_velocity_error_m_s=dyn_vel_error,
        ),
        "DepthSensor": entry(
            depth_error < 0.02 and delta[2] < -0.5, max_pose_z_error_m=depth_error
        ),
        "IMUSensor": entry(
            imu_gyro_peak > 0.1 and np.isfinite(values(track, "IMUSensor")).all(),
            peak_yaw_rate_rad_s=imu_gyro_peak,
        ),
        "MagnetometerSensor": entry(
            mag_error < 0.02 and np.ptp(yaw) > 30, max_error_vs_rotated_unit_field=mag_error
        ),
        "DVLSensor": entry(
            0 < beam_min < beam_max < 25 and dvl_error < 0.05,
            four_beam_range_span_m=[beam_min, beam_max],
            max_body_velocity_error_m_s=dvl_error,
        ),
        "RangeFinderSensor": entry(
            1 < range_change < 2, range_decrease_on_1_5m_approach_m=range_change
        ),
        "CollisionSensor": entry(
            contact_ticks > 0 and contact_free == 0,
            free_ticks=len(track),
            free_hits=contact_free,
            contact_hits=contact_ticks,
        ),
        "AbuseSensor": entry(
            np.any(flags == 1) and np.any(flags == 0),
            threshold_m_s2=0.5,
            flagged_ticks=int((flags == 1).sum()),
            total_ticks=len(track),
        ),
        "GPSSensor": entry(
            cave_fixes == 0 and len(surface_errors) == len(shallow) and max(surface_errors) < 0.05,
            cave_ticks=len(track),
            cave_fixes=cave_fixes,
            shallow_fixes=len(surface_errors),
            shallow_ticks=len(shallow),
            max_shallow_pose_error_m=max(surface_errors, default=None),
        ),
    }


def named_target_follow():
    # The target is a separately controlled vehicle. The stock game mode can
    # resolve its agent_name in FollowTask's ToFollow configuration.
    cfg = scenario([sensor("PoseSensor")])
    cfg.pop("main_agent", None)
    follower = cfg["agents"][0]
    follower["agent_name"] = "follower"
    leader = deepcopy(follower)
    leader.update(agent_name="leader", location=[0, -52.3, -38.5])
    cfg["agents"].append(leader)
    follower["sensors"].extend(
        [
            sensor("FollowTask", ToFollow="leader", MinDistance=5, OnlyWithinSight=False),
            {
                **sensor(
                    "FollowTask",
                    ToFollow="leader",
                    MinDistance=5,
                    OnlyWithinSight=True,
                    FOVRadians=1.5,
                ),
                "sensor_name": "VisibleFollow",
            },
        ]
    )
    nearby = [0, -53.7, -38.5]
    measurements = {}
    with holoocean.make(scenario_cfg=cfg, show_viewport=False, frames_per_sec=False) as env:
        leader_action = np.asarray([*leader["location"], 0, 0, YAW], dtype=np.float32)
        for name, position, yaw in [
            ("start", START, YAW),
            ("approach", nearby, YAW),
            ("withdraw", START, YAW),
            ("turn_away", START, 0),
        ]:
            action = np.asarray([*position, 0, 0, yaw], dtype=np.float32)
            for _ in range(125):
                env.act("leader", leader_action)
                env.act("follower", action)
                state = env.tick()
            pose = state["follower"]["PoseSensor"]
            separation = state["leader"]["PoseSensor"][:3, 3] - pose[:3, 3]
            measurements[name] = {
                "com_distance_m": float(np.linalg.norm(separation)),
                "follower_yaw_deg": float(np.degrees(np.arctan2(pose[1, 0], pose[0, 0]))),
                "distance_only_reward": float(state["follower"]["FollowTask"][0]),
                "visible_only_reward": float(state["follower"]["VisibleFollow"][0]),
                "distance_only_terminal": bool(state["follower"]["FollowTask"][1]),
                "visible_only_terminal": bool(state["follower"]["VisibleFollow"][1]),
            }

    forward = [measurements[k] for k in ("start", "approach", "withdraw")]
    turned = measurements["turn_away"]
    # For equally oriented, identical AUVs, the COM separation also matches
    # the actor separation used for the default target socket.
    formula_errors = [
        abs(m["distance_only_reward"] - 100 * (1 - m["com_distance_m"] / 5)) for m in forward
    ]
    start_reward, near_reward, retreat_reward = [m["distance_only_reward"] for m in forward]
    passed = (
        max(formula_errors) < 1
        and near_reward > max(start_reward, retreat_reward) + 15
        and all(m["visible_only_reward"] == m["distance_only_reward"] > 1 for m in forward)
        and turned["visible_only_reward"] == 0
        and turned["distance_only_reward"] > 1
        and abs(turned["follower_yaw_deg"]) < 5
        and not any(
            m["visible_only_terminal"] or m["distance_only_terminal"] for m in measurements.values()
        )
    )
    return entry(
        passed,
        target_agent="leader",
        min_distance_m=5,
        fov_radians=1.5,
        named_target_stations=measurements,
        max_aligned_reward_error=max(formula_errors),
    )


def tasks(native_factory):
    goal = [0, -53.5, -38.5]
    suite = [
        sensor(
            "DistanceTask",
            GoalLocation=goal,
            Interval=0.2,
            GoalDistance=0.25,
            MaximizeDistance=False,
            **{"3dDistance": True}
        ),
        sensor("LocationTask", GoalLocation=goal, GoalDistance=0.25),
        sensor("FollowTask", ToFollow="CaveCheckMarker", MinDistance=5.0, OnlyWithinSight=False),
        sensor("RangeFinderSensor", LaserAngle=0, LaserMaxDistance=20),
        sensor("CupGameTask"),
        sensor("CleanUpTask"),
        sensor("WorldNumSensor", Key="TotalTrash"),
        sensor("BallLocationSensor", Key="BallLocation"),
    ]
    # The BallLocationSensor client class uses the WorldNumSensor native backend.
    suite[-1]["sensor_name"] = "BallLocationSensor"
    with holoocean.make(
        scenario_cfg=scenario(suite), show_viewport=False, frames_per_sec=False
    ) as env:
        before = hold(env, START, YAW, 10)
        env.spawn_prop("sphere", location=[0, -52.3, -38.5], scale=0.6, tag="CaveCheckMarker")
        middle = hold(env, START, YAW, 18)
        near = hold(env, goal, YAW, 90)
    data = before + middle + near
    dist_hits = int((values(near, "DistanceTask")[:, 0] > 0).sum())
    loc_before, loc_after = before[-1]["LocationTask"].tolist(), near[-1]["LocationTask"].tolist()
    follow_rewards = [float(group[-1]["FollowTask"][0]) for group in [before, middle, near]]
    forward_ranges = [float(group[-1]["RangeFinderSensor"][0]) for group in [before, middle, near]]
    follow = named_target_follow()
    follow["tagged_prop_control"] = {
        "tag": "CaveCheckMarker",
        "before_spawn_after_spawn_and_after_approach_rewards": follow_rewards,
        "before_spawn_after_spawn_and_after_approach_ray_m": forward_ranges,
        "prop_detected_by_rangefinder": forward_ranges[0] > forward_ranges[1] + 1.0
        and forward_ranges[1] > forward_ranges[2] + 1.0,
    }
    report = {
        "DistanceTask": entry(
            dist_hits > 0 and near[-1]["DistanceTask"][1] == 1,
            intermediate_rewards=dist_hits,
            end=near[-1]["DistanceTask"].tolist(),
        ),
        "LocationTask": entry(
            loc_before == [0, 0] and loc_after == [1, 1], before=loc_before, after=loc_after
        ),
        "FollowTask": follow,
    }
    for key in ("CupGameTask", "CleanUpTask", "WorldNumSensor", "BallLocationSensor"):
        report[key] = {
            "status": "requires world-specific task or state producer",
            "observed_values": np.unique(values(data, key), axis=0).tolist(),
        }
    registered = '"AvoidTask"' in native_factory
    report["AvoidTask"] = {
        "client_registered": "AvoidTask" in SensorDefinition._sensor_keys_,
        "native_factory_registered": registered,
        "status": "inspect native factory; no runtime attempt",
    }
    return report


def reference_vehicles():
    records = {}
    for vehicle, scheme in [("BlueROV2", 1), ("TorpedoAUV", 0)]:
        suite = [sensor("PoseSensor"), sensor("CollisionSensor")]
        with holoocean.make(
            scenario_cfg=scenario(suite, yaw=0, vehicle=vehicle, scheme=scheme),
            show_viewport=False,
            frames_per_sec=False,
        ) as env:
            if vehicle == "BlueROV2":
                warm = hold(env, START, 0, 30)
                run = hold(env, [1, -55, -38.5], 0, 80)
            else:
                warm = [env.step(np.zeros(5)) for _ in range(12)]
                run = [env.step(np.array([0, 0, 0, 0, 50])) for _ in range(50)]
        shift = (run[-1]["PoseSensor"][:3, 3] - warm[-1]["PoseSensor"][:3, 3]).tolist()
        hits = int(values(run, "CollisionSensor").sum())
        records[vehicle] = entry(
            shift[0] > 0.5 and hits == 0, displacement_m=shift, collision_ticks=hits
        )
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="Matching HoloOcean source checkout")
    args = parser.parse_args()
    factory = args.repo / "engine/Source/Holodeck/ClientCommands/Private/AddSensorCommand.cpp"
    if not factory.is_file():
        parser.error(f"HoloOcean native sensor registry not found at {factory}")
    native_factory = factory.read_text(encoding="utf-8")
    results = {
        "client_version": holoocean.__version__,
        "scenario": SCENARIO,
        "navigation": navigation(),
        "tasks": tasks(native_factory),
        "reference_vehicles": reference_vehicles(),
    }
    output = HERE / "results" / "navigation_tasks.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Saved navigation and task measurements to {output}")
