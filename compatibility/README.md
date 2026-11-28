# CaveWorld compatibility in HoloOcean 2.3.0

Tested November 27, 2026 on the installed Windows package. The inventory comes from the active Python client's 13 agent entries and 39 sensor and task entries. The tests use the simulation maps `UuvCave` and `UuvCaveHeadlights`, which share the cave mesh and collision geometry. The standalone free-camera map `UuvCaveExplore` runs a different game mode.

The upstream comparison records which findings also occur in BYU's stock world and how the cave fares against released source and tests. [Official HoloOcean release comparison](UPSTREAM.md)

Nine agents spawned and 35 sensor or task types ran. Four agents lack spawn classes, three sensors require unavailable skeletal agents, and one task lacks a native factory entry. The tests used compatible hosts. Only HoveringAUV completed the 27.55 m route. The other vehicle tests measured basic command response.

## Vehicles

| Agent in the Python scenario | Observed behavior and setup |
|---|---|
| `HoveringAUV` | Ready for cave piloting. Traveled 27.55 m along the test passage with zero collisions. A separate intentional wall contact triggered the collision sensor. |
| `BlueROV2` | Pose control moved the ROV 0.97 m forward. In a separate wall approach its single-beam sonar tracked the wall. |
| `TorpedoAUV` | Fin and propeller scheme 0 moved it 1.29 m forward under 50% throttle, with zero collision ticks. The HoveringAUV keyboard pilot uses a different controller. |
| `CougUV` | The propeller command produced 1.71 m more forward travel than neutral inside the passage. |
| `SurfaceVessel` | Twin thrust produced forward motion at the water surface above the cave. Use a surface spawn for surface work. |
| `SphereAgent` | Moved 1.225 m in the commanded direction using its planar kinematic controller. Suitable as a moving test target. |
| `UavAgent` | Spawned in the air above the cave. The quadcopter climbed 2.33 m under thrust and fell 3.42 m with zero thrust over the same interval. |
| `FixedWing` | Responded horizontally under both pose and thruster control. It lost 15.41 m of altitude in 2.5 s under a level pose command. These trials did not establish sustained level flight. |
| `TurtleAgent` | Spawned but stayed stationary near the floor and at maximum forward input for 120 ticks in clear midwater. Unreal reported that the turtle body mesh uses **Complex As Simple** collision, which prevents dynamic simulation. Add simple or convex collision to the turtle body, select **Simple And Complex**, recook and retest. |
| `ScubaDiver` | Missing from the packaged game mode's spawn map. Requires a supported vehicle implementation, a non-null Blueprint binding and a cooked asset. |
| `NavAgent`, `AndroidAgent`, `HandAgent` | The corresponding game-mode entries are present with null classes. Supply and cook compatible pawn Blueprints and bind them in the game mode before using these names. |

The unavailable classes were checked against the game mode loaded by the packaged executable. No attempted spawn is claimed for those four classes. [Packaged class map and vehicle trials](results/vehicles.json) · [Underwater vehicle checks](results/navigation_tasks.json) · [Original cave route](../results/acceptance.json)

## Sensors and task channels

| Sensor or channel | Result in the installed cave |
|---|---|
| `PoseSensor`, `LocationSensor`, `OrientationSensor`, `RotationSensor` | Passed a translation, dive and turn. The independent location and orientation outputs agreed with the pose matrix. Yaw changed by over 40°. |
| `VelocitySensor`, `DynamicsSensor`, `IMUSensor`, `MagnetometerSensor` | Passed motion-response checks. Integrated velocity agreed with the displacement within 0.001 m. The IMU responded during yaw, and the magnetometer tracked the configured field as the vehicle turned. |
| `DepthSensor` | Vehicle depth worked. The signed vertical reading matched the co-located pose during the dive. |
| `DVLSensor`, `RangeFinderSensor` | Passed. All four DVL beams returned cave ranges (2.19–10.45 m) and velocity agreed with the body-frame reference. The forward rangefinder measured a 1.47 m decrease during a commanded 1.5 m approach. |
| `CollisionSensor`, `AbuseSensor` | Passed positive and negative controls. The collision flag was clear for 250 free-motion ticks and fired on 94 wall-contact ticks. The acceleration-limit channel switched states during motion with its threshold set to 0.5 m/s². |
| `GPSSensor` | Works near the surface. With a 2 m reception-depth setting it delivered 35/35 fixes near 0.75 m depth and 0/250 in the submerged passage. |
| `ImagingSonar`, `ProfilingSonar`, `SinglebeamSonar` | All three measured a 0.975 m shift in the main echo during a 1.00 m wall approach. |
| `SidescanSonar` | Both swaths detected the sloping cave floor. First returns moved closer on both sides during a 1 m descent. |
| `RGBCamera`, `CameraSensor`, `ViewportCapture` | Each returned a textured, illuminated image. At the same pose with both headlights off, the image went dark. |
| `RaycastLidar` | Geometric ranges agreed with a co-located collision ray at two standoffs. |
| `DepthCamera` | **Incorrect metric depth in the installed package.** It reported about 487 m at a 3.92 m wall and 1,000 m at a 2.94 m wall. Unreal logged missing depth materials. With the source materials available and **Render CustomDepth Pass** enabled on the cave mesh, the editor camera agreed with the reference ray within 0.044 m, including a run with the lights off. Enable that pass on the saved mesh component and include the depth post-processing materials (particularly `/Game/PostProcessingMaterials/DepthEffectMaterial_GLSL`) when recooking the package. |
| `SemanticSegmentationCamera` | Initializes, but all cave-wall pixels are background in the installed map. In a temporary run, enabling custom depth and assigning the cave mesh Rock stencil 17 produced the documented rock color (RGB 153, 115, 9). Save those component settings and recook for persistent labels. |
| `RaycastSemanticLidar` | Points, distances and the wall instance ID work. Cave-wall points have class 0 by default. The temporary Rock-stencil control returned class 17. Use the same mesh labeling setup as the semantic camera. |
| `AcousticBeaconSensor`, `OpticalModemSensor` | Both exchanged the exact test payloads between two AUVs about 1.8 m apart. Configure a peer and distinct modem/beacon IDs. Turning one vehicle about 90° prevented optical delivery while the acoustic link still delivered. |
| `BSTSensor` | Returned biomass, salinity and temperature from its configured profiles. A custom temperature function returned 16.25 °C. Supply measured profiles for site-specific water properties. |
| `DistanceTask`, `LocationTask` | Work with a configured goal in the passage. Approaching the goal produced intermediate distance rewards, then a terminal flag and a location reward. |
| `FollowTask` | Works when `ToFollow` is a second vehicle's `agent_name`. Closing from 2.70 m to 1.40 m raised the reward from 46.0 to 71.9. Turning away with `OnlyWithinSight=True` dropped the reward to zero. A spawned sphere referenced by its tag gave zero reward. |
| `WorldNumSensor`, `BallLocationSensor`, `CupGameTask`, `CleanUpTask` | CaveWorld has no cup-game or cleanup state producer. With the tested keys, these channels returned only zero. A separate run requesting `CupGameConfig` was rejected by the game mode and the test process terminated. A working setup needs the corresponding world state, commands and task actors. |
| `JointRotationSensor`, `PressureSensor`, `RelativeSkeletalPositionSensor` | Require `AndroidAgent` or `HandAgent`. The client rejected all three on HoveringAUV before launch, and neither required host has a spawn class in this build. Here `PressureSensor` measures joint contact. Use `DepthSensor` for underwater vehicle depth. |
| `AvoidTask` | Listed by Python but missing from the native add-sensor factory in this version. Requires engine-side registration and a compatible target. Checked at the factory boundary; no runtime pass is claimed. |

The sonar tests validate geometric returns. The package uses generic rock acoustic impedance. [Navigation and task readings](results/navigation_tasks.json) · [Sonar, communications and water-property tests](results/acoustic_environment.json) · [Packaged perception results](results/perception.json) · [Editor depth-camera control](results/perception-editor-depth.json) · [HoloOcean's custom-level semantic camera guidance](https://byu-holoocean.github.io/holoocean-docs/v2.3.0/sensors/sensors/semantic-segmentation-camera-sensor.html)

## Repeat the tests

Run the following from the root of this cave repository after installing its Windows package with the 2.3.0 client. Set `$officialCheckout` to the HoloOcean v2.3.0 source directory used for that build. These scripts launch offscreen game instances and write new measurements under `compatibility/results`. The semantic control changes its temporary game instance.

```powershell
python compatibility/vehicles.py
python compatibility/navigation_tasks.py --repo $officialCheckout
python compatibility/acoustic_environment.py
python compatibility/perception.py
```

To repeat the editor depth-camera control with the source project and the local Unreal Engine installation, run the following in the same environment.

```powershell
python compatibility/perception.py --repo $officialCheckout --editor-depth-control 'C:\Program Files\Epic Games\UE_5.3\Engine\Binaries\Win64\UnrealEditor.exe'
```
