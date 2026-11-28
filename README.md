# HoloOcean Cave World

An underwater cave for AUV navigation and sonar experiments in HoloOcean. The port uses Paul-Antoine Le Tolguenec’s Gazebo cave geometry. It includes an editable Unreal level, a headlights-only version, and a free-flight map for exploring the passage. Tested on Windows with Unreal Engine 5.3 and the official HoloOcean **2.3.0** and **2.4.0** releases. [Mesh provenance and credits](CREDITS.md) · [Release compatibility](compatibility/UPSTREAM.md)

[![A rear three-quarter view of the HoveringAUV descending through a rock tunnel lit by its headlights](results/hovering-auv-headlights.gif)](results/hovering-auv-headlights.mp4)

The HoveringAUV descends through `UuvCaveHeadlights` using only its two headlights. For this recording, one lamp sits higher and farther aft so its beam also lights the vehicle frame. [Watch the 8-second MP4](results/hovering-auv-headlights.mp4)

## Build and install on Windows

You need Git access to BYU’s HoloOcean source, Unreal Engine 5.3, Visual Studio 2022 with the C++ game development workload and Windows SDK, and Python 3.12. BYU describes the GitHub/Epic account setup in its installation guide. The five cave assets are included here. HoloOcean and Unreal supply the engine and built-in content. [BYU installation guide](https://byu-holoocean.github.io/holoocean-docs/v2.4.0/usage/installation.html) · [Development prerequisites](https://byu-holoocean.github.io/holoocean-docs/v2.4.0/develop/start.html)

In PowerShell, start in a directory where both repositories can live side by side. If you already have either checkout, use its existing path. These commands use HoloOcean 2.4.0. For 2.3.0, select the corresponding Git tag and install that checkout’s Python client in its own environment.

```powershell
git clone --branch v2.4.0 https://github.com/byu-holoocean/HoloOcean.git HoloOcean
git clone https://github.com/mohammedayaanpb/holoocean-cave-world.git
Set-Location holoocean-cave-world

conda create -n holoocean-cave python=3.12 pip tk -y
conda activate holoocean-cave
$holo = (Resolve-Path ..\HoloOcean).Path
python -m pip install -e "$holo\client" "numpy>=2" pillow
.\install_world.ps1 -HoloOceanRoot $holo -Python (Get-Command python).Source
```

The installer copies the assets to `engine/Content/CaveWorld` in your HoloOcean checkout, builds the editor target and cooks the three maps. A first build can take several minutes to compile shaders. The package goes under `%LOCALAPPDATA%\holoocean\<version>\worlds\CaveWorld`. To build in a separate package directory, set `$env:HOLODECKPATH` to the parent of the version folder before running the installer and keep it set when launching the world. For an Unreal installation outside the default Epic Games directory, pass `-EngineRoot` with its path.

## Explore and pilot

Run these commands from the root of this repository with the matching Python environment active.

| Activity | PowerShell command | Controls or behavior |
|---|---|---|
| Fly around the cave | `.\explore_cave.cmd` | Click the game window. Aim with the mouse, move with W/A/S/D, rise with E and descend with Q. Alt+F4 closes the window. Pass `2.3.0` or `2.4.0` to select the build explicitly. |
| Pilot the HoveringAUV | `python pilot_cave.py` | W/S for surge, A/D for strafe, arrow keys left/right for yaw, E/Q for depth. Release to hover. Esc quits. The vehicle starts facing the descending passage. |
| Watch the AUV and live sonar | `python watch_cave.py --headlights-only` | The AUV follows the recorded route using its headlights. Space in the sonar window pauses or resumes. Omit the flag to add the three fixed lights. |

For Python experiments, load `UuvCave-HoveringImagingSonar` or `UuvCaveHeadlights-HoveringImagingSonar`. The scenario spawns a HoveringAUV and configures pose, collision, wall, floor and ceiling ranges, and imaging sonar. At 30 simulation ticks per second the sonar produces two frames per second.

```python
import holoocean

with holoocean.make("UuvCaveHeadlights-HoveringImagingSonar") as env:
    hold_pose = [-9, -55, -29.5, 0, 0, 90]
    for _ in range(60):
        state = env.step(hold_pose)
        if "ImagingSonar" in state:
            print(state["ImagingSonar"].shape)
```

## Check your installation

```powershell
python verify_cave.py --check-view --output-dir run-results
```

The check drives a five-waypoint route and compares sonar echoes with Unreal collision rays and intersections with the original mesh. It also checks collisions, floor and ceiling ranges, and viewport visibility. The recorded 2.4.0 Windows run traveled **27.55 m with zero collisions**. Across the five stops the largest difference between the imaging sonar and the forward collision ray was **0.11 m**. The results here validate geometry and movement. Absolute sonar intensity uses generic rock material properties. [Recorded 2.4.0 route](compatibility/results/upstream_route_packaged_240.json) · [Wall echoes](results/wall_echoes.png)

The release comparison includes **35 selected upstream tests on 2.3.0** and **36 on 2.4.0**, all passing. It also records limitations. The packaged depth camera needs its depth materials and custom-depth setup. Semantic camera/lidar labels require setting the rock stencil on the mesh; the 2.4.0 semantic sonar reads the cave actor’s tag. [Vehicle and sensor inventory](compatibility/README.md) · [Upstream tests and limitations](compatibility/UPSTREAM.md)

## Regenerate the geometry (optional)

The installer uses the saved Unreal assets. To reproduce the mesh reduction, use a separate Python environment. The script downloads the source STL from the pinned upstream revision, verifies its SHA-256, and reduces it from 1,866,034 triangles to 110,000.

```powershell
conda create -n cave-mesh python=3.12 pip -y
conda run -n cave-mesh python -m pip install numpy==1.26.4 fast-simplification==0.2.0
conda run -n cave-mesh python prepare_mesh.py --source .mesh-cache/seabed.stl --output .mesh-cache/seabed-110k.stl
```

To recreate the maps, use a disposable HoloOcean checkout with a built editor. Set `$holo` to that checkout. This command writes to its `engine/Content/CaveWorld` directory. If you adopt regenerated assets, copy the five reviewed files back into this repository’s `Content/CaveWorld` directory before using the installer.

```powershell
$env:CAVE_STL = (Resolve-Path .mesh-cache/seabed-110k.stl).Path
$editor = 'C:\Program Files\Epic Games\UE_5.3\Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
$script = (Resolve-Path build_level.py).Path
& $editor "$holo\engine\Holodeck.uproject" -run=pythonscript "-script=$script" '-EnablePlugins=PythonScriptPlugin,GeometryScripting,EditorScriptingUtilities' -nullrhi -nosound -unattended -nop4
```

To reproduce the source-mesh clearance result, run `python tools/source_clearance.py` with NumPy, SciPy and trimesh installed and the original mesh in `.mesh-cache`. This computes a lower bound on the distance from the measured vehicle centerline to the walls. The measured positions, sonar frames and clearance result are included. [Measurements](results/measurements.npz) · [Source-mesh clearance](results/source_clearance.json)
