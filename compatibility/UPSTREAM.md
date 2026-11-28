# CaveWorld against the official HoloOcean releases

Checked November 27, 2026 on Windows with Unreal Engine 5.3 and Python 3.12. The comparison used BYU's released Git tags. The original CaveWorld package used 2.3.0. The 2.4.0 trials used a separate checkout, matching Python client and independently built Unreal binaries.

| Official baseline | What was compared |
|---|---|
| [BYU v2.3.0, 49e7055](https://github.com/byu-holoocean/HoloOcean/tree/49e70552dfd97273b7dfbe755fbe65d7738b24b7) | The local checkout's HEAD is this exact commit. The installed Python client imports from the checkout. The tracked client, native engine source, engine configuration and stock agent assets matched the tag. The custom maps, mesh, material, package metadata and cave scripts are local additions. |
| [BYU v2.4.0, 99fc3d7](https://github.com/byu-holoocean/HoloOcean/tree/99fc3d79b2972bee7af76393d249865673c03398) | BYU's default `release` branch and latest release tag resolved to this commit. A clean checkout received copies of the five cave assets. SHA-256 checks confirmed the maps, mesh and material matched the originals. The official 2.4 client has 14 vehicle entries and 48 sensor and task entries. The additions relative to 2.3 are `HuskyVehicle` and nine sonar types. |

The Git refs, per-file hashes, installed package manifest, stock asset comparison and both release inventories are recorded together. Executable and package-index paths in the published JSON are relative to the named HoloOcean package directory. The source provenance uses paths relative to the upstream checkout. [Source and asset provenance](results/upstream_sources.json)

## Matched 2.4.0 engine and client

**36 of 36 selected official 2.4.0 tests passed on the packaged cave in 153.65 seconds.** All 17 launches used `UuvCaveHeadlights`. This selection includes the matching 2.4 cases for the 2.3 capabilities below and an additional underwater-current response test in three axes. The runner translated the test fixtures to the cave and omitted a session-wide Linux CI GPU-lock hook that imports `fcntl` on Windows. The original test modules and assertions ran. Eight separate upstream sonar-image comparisons depend on the particular surfaces in BYU's `RaycastSonarTestWorld`; those cases are excluded. The measured approach tests below validate those sonar models against the cave's own geometry. [Official 2.4 test results and exclusions](results/upstream_replay_240.json) · [BYU v2.4.0 tests](https://github.com/byu-holoocean/HoloOcean/tree/99fc3d79b2972bee7af76393d249865673c03398/client/tests)

**The unchanged cave assets also passed in a packaged 2.4.0 Win64 Development build.** The existing installer built and cooked all three maps with the official engine. The matching official client loaded the registered package by name. On the five-waypoint route, HoveringAUV traveled **27.55 m** with **zero collisions**. All 901 ticks had ceiling and floor returns. The largest imaging-sonar error against the forward collision ray at the five stations was **0.107 m**. The offscreen viewport also passed its visibility check at all five. [Packaged route and camera visibility](results/upstream_route_packaged_240.json) · [Package provenance](results/upstream_sources.json)

The 2.4 editor loaded the original `UuvCave` map and completed all five waypoint checks. HoveringAUV traveled 27.54 m, stayed between the measured floor and ceiling for all 901 ticks, and triggered zero collisions. The largest difference between the legacy imaging sonar's central echo and the forward collision ray at those stops was 0.107 m. [Editor route measurements](results/upstream_route_editor_240.json)

The new `HuskyVehicle` traveled 27.12 m farther forward than neutral in a two-second wheel-command trial on a temporary dry, level platform above the cave. The 2.4 turtle remained stationary in clear midwater and above the same platform. Unreal reported the same `ComplexAsSimple` collision error. The 2.4 game mode gained a Husky spawn class and still lacked bindings for the same four agents as the stock 2.3 game mode. [2.4 vehicle trials](results/upstream_vehicles_240.json)

All nine new sonar types returned usable ranges in the standalone editor with the lights off. The four GPU sonars, four raycast sonars and semantic raycast single-beam sonar measured echo shifts of 0.914–0.975 m during a measured 0.996–0.997 m approach to a wall or floor. These are checks of geometric returns. The semantic sonar reported class 0 on the original cave. Giving the cave **actor** the `Rock` tag in a temporary run changed the sonar label to class 17 at both distances. The semantic camera and lidar use the mesh component's custom-depth stencil. [New sonar measurements](results/upstream_sonar_240.json) · [Semantic sonar control](results/upstream_semantic_sonar_240_control.json) · [2.4 sonar API](https://byu-holoocean.github.io/holoocean-docs/v2.4.0/holoocean/sensors.html)

The 2.4 GPU and raycast imaging sonars also responded to the cave material in both runtimes. Using a medium with the same acoustic impedance as the configured rock suppressed the central echo at both wall distances, while the geometric ranges remained 4.38 m and 3.39 m. This confirms the material dependence in those two models. The rock constants are generic, and these tests do not establish field-calibrated echo intensity. [Editor impedance control](results/upstream_sonar_material_240.json) · [Packaged impedance control](results/upstream_sonar_material_240_packaged.json)

The **packaged executable passed the same nine new sonar tests**. The two RGB camera types, viewport capture and geometric lidar also passed on the headlights-only map. Depth-camera and semantic setup still matter in this build. For walls at 3.92 m and 2.94 m, the depth camera returned about 247 m and 1,000 m. The final package contains the GPU sonar material and omits both depth-camera materials. The semantic camera and lidar identified rock after enabling the transient stencil control. [Packaged sonar tests and asset inventory](results/upstream_sonar_240_packaged.json) · [Packaged camera and lidar tests](results/upstream_perception_packaged_240.json)

## Official tests on the installed 2.3.0 package

**35 of 35 selected upstream pytest cases passed.** The 10 vehicle cases exercise HoveringAUV, BlueROV2, TorpedoAUV, CougUV and SurfaceVessel. The 19 sensor cases and six rotation cases cover IMU, DVL, depth, pose, magnetometer, rangefinder, communication payloads, sensor cadence and attachment transforms, among other assertions. The replay took the test bodies and assertions from BYU's pinned commit and changed the fixtures to launch the packaged `UuvCaveHeadlights` level. All 16 simulator launches used that map.

Of those cases, 32 used submerged cave starts. Two buoyancy controls used the water surface and one imaging-sonar control used an empty location. Positive wall detection was measured separately in the passage by comparing the echo with a collision ray and the source STL. [Official test IDs, adaptations and outcomes](results/upstream_replay.json) · [Cave wall and floor sonar trials](results/acoustic_environment.json) · [BYU v2.3.0 tests](https://github.com/byu-holoocean/HoloOcean/tree/49e70552dfd97273b7dfbe755fbe65d7738b24b7/client/tests)

## Where the 2.3.0 limitations originate

| Finding | Comparison |
|---|---|
| Depth camera | The stock Ocean Windows package contains both depth post-process materials. The installed CaveWorld cook omits both and logs failed loads. With source materials present and custom depth enabled on the mesh, the editor measured the wall within 4.4 cm. Include the depth materials in the cook and enable the mesh's custom-depth pass for usable metric images. [Packaged readings](results/perception.json) · [Editor comparison](results/perception-editor-depth.json) |
| Semantic camera and semantic lidar | The cave mesh defaults to class 0. Temporarily enabling custom depth and assigning the official Rock stencil (17) gave the expected class through both sensor paths. Saving those component settings and recooking makes the label persistent. [Local positive control](results/perception.json) · [Official semantic camera documentation](https://byu-holoocean.github.io/holoocean-docs/v2.3.0/sensors/sensors/semantic-segmentation-camera-sensor.html) |
| Turtle and four unavailable agents | BYU's stock `Ocean/Rooms-DataGen` turtle and the cave turtle both moved 0 m over 120 maximum-thrust ticks and logged the same turtle-body collision warning. All entries in the stock and cave spawn maps matched. Both lack usable spawn classes for `NavAgent`, `AndroidAgent`, `HandAgent` and `ScubaDiver`. [Stock measurements](results/upstream_stock_230.json) · [Cave vehicle measurements](results/vehicles.json) |
| Task channels | `AvoidTask` appears in the upstream Python registry and has no entry in the native add-sensor factory. The cup-game and cleanup channels depend on gameplay actors and world state absent from the cave. [Official native factory](https://github.com/byu-holoocean/HoloOcean/blob/49e70552dfd97273b7dfbe755fbe65d7738b24b7/engine/Source/Holodeck/ClientCommands/Private/AddSensorCommand.cpp) · [Cave task probes](results/navigation_tasks.json) |
| Visual water and tides | The cave builder supplies underwater lighting and fog. The 2.3 water-fog and surface-tide commands look for dedicated tagged water volumes and a water surface, which the builder does not place. Applications that require these visual effects need the corresponding actors. [BYU's world setup guide](https://byu-holoocean.github.io/holoocean-docs/v2.3.0/develop/env-docs/create-env.html#water) |

The detailed local inventory covers all 13 vehicle types and 39 sensor and task entries in 2.3.0, including host restrictions and test conditions. [Full installed-package compatibility table](README.md)

## Reproducing the comparisons

Run the commands from the root of this cave repository. Set `$officialCheckout` to an authorized local copy of the official release you are testing. Activate that release's HoloOcean Python environment with pytest available. The source checkout supplies the native project and the pinned upstream tests. The replay runner records each outcome, node ID, fixture spawn and map argument. [Setup instructions](../README.md) · [Replay runner](upstream_replay.py)

For **2.3.0**, run the following after installing the cave using the v2.3.0 checkout.

```powershell
$env:PYTHONPATH = Join-Path $officialCheckout 'client/src'
python compatibility/upstream_replay.py --tag v2.3.0 --repo $officialCheckout
```

For **2.4.0**, select the separate v2.4.0 checkout and install the cave with the matching client. For an isolated installation, set `HOLODECKPATH` to a dedicated package root before running the installer and retain that value when running the tests.

```powershell
$env:PYTHONPATH = Join-Path $officialCheckout 'client/src'
python verify_cave.py --check-view
python compatibility/upstream_replay.py --tag v2.4.0 --repo $officialCheckout
python compatibility/upstream_sonar.py $officialCheckout --packaged
```

For the optional **2.4.0 editor route control**, the editor adapter needs the built `HolodeckEditor Win64 Development` module and the five cave assets in the HoloOcean checkout's `engine/Content/CaveWorld`. In editor mode the legacy octree sonar looks for `materials.csv` two directories above `engine`. The recorded trial placed the cave package's acoustic material table there in an isolated directory. Run `python compatibility/upstream_editor.py $officialCheckout --output-dir editor-route-results`. [Editor route runner](upstream_editor.py)
