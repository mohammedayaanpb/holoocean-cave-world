# Credits and licenses

## Cave geometry

Paul-Antoine Le Tolguenec authored the Gazebo model in `uuv_cave_world`. This HoloOcean port uses `models/tutorial_seabed/meshes/seabed.stl` from commit `c1d2e0da3b5d1d3a9c0e26a2f55f8625709fe250`. The source package declares the Apache License, Version 2.0. Its terms and attribution accompany the geometry in `Content/CaveWorld/SM_UuvCave.uasset` and any regenerated copy. [Pinned source mesh](https://github.com/Paul-antoineLeTolguenec/uuv_cave_world/blob/c1d2e0da3b5d1d3a9c0e26a2f55f8625709fe250/models/tutorial_seabed/meshes/seabed.stl) · [Upstream package manifest](https://github.com/Paul-antoineLeTolguenec/uuv_cave_world/blob/c1d2e0da3b5d1d3a9c0e26a2f55f8625709fe250/package.xml) · [Apache License, Version 2.0](licenses/Apache-2.0.txt)

The port reduced the mesh from 1,866,034 triangles to 110,000. It preserved the Gazebo model's scale factor of 5 and vertical offset of −40 m, converted metres to Unreal centimetres, and reflected the Y axis. A source vertex `(x, y, z)` becomes `(500x, −500y, 500z − 4000)` in Unreal. The static mesh uses double-sided triangle collision so an AUV can interact with the interior walls. [Gazebo placement](https://github.com/Paul-antoineLeTolguenec/uuv_cave_world/blob/c1d2e0da3b5d1d3a9c0e26a2f55f8625709fe250/models/tutorial_seabed/model.sdf) · [Mesh reduction](prepare_mesh.py) · [Unreal import](build_level.py)

| Geometry artifact | Bytes | SHA-256 |
|---|---:|---|
| Upstream `seabed.stl` | 93,301,784 | `168b971d3d8eec12f71fdad1a47ed1a6b9872fe7de005370d500bfe0df71ab36` |
| Reduced `seabed-110k.stl` used for import | 5,500,084 | `00887dcf825cc428c18ead0cec20a73cc68e02a7894c27489d7e83fd180f048c` |
| Saved `Content/CaveWorld/SM_UuvCave.uasset` | 3,247,804 | `3646f1b5dc8ae906c1066f56ec09cf5e77ebeb43f6a0a13921ed4e3e87825de4` |

The two STL entries identify the build inputs. The saved Unreal asset is distributed in this repository. The upstream cave project also credits the UUV Simulator team for the original Gazebo simulation environment. [UUV Simulator publication](https://doi.org/10.1109/OCEANS.2016.7761080)

## HoloOcean

HoloOcean is developed by the Field Robotic Systems Lab (FRoSt Lab) at Brigham Young University and builds on Holodeck from BYU's Perception, Control and Cognition Lab. HoloOcean's vehicle dynamics, sensors and client provide the simulator used by this world. BYU's license identifies the MIT-licensed portions and the components subject to Epic's Unreal Engine terms. [HoloOcean license](https://github.com/byu-holoocean/HoloOcean/blob/v2.4.0/LICENSE) · [Official citation guidance](https://byu-holoocean.github.io/holoocean-docs/v2.4.0/index.html#attribution-and-relevent-publications)

- E. Potokar, S. Ashford, M. Kaess and J. G. Mangelson. *HoloOcean: An Underwater Robotics Simulator*. IEEE ICRA, 2022. [Paper](https://doi.org/10.1109/ICRA46639.2022.9812353)
- E. Potokar, K. Lay, K. Norman, D. Benham, T. Neilsen, M. Kaess and J. G. Mangelson. *HoloOcean: Realistic Sonar Simulation*. IEEE/RSJ IROS, 2022. [Paper](https://www.cs.cmu.edu/~kaess/pub/Potokar22iros.html)
- B. Romrell, A. Austin, B. Meyers, R. Anderson, C. Noh and J. G. Mangelson. *A Preview of HoloOcean 2.0*. 2025. [Preprint](https://arxiv.org/abs/2510.06160)

## Unreal Engine and Starter Content

CaveWorld uses Unreal® Engine. Unreal® is a trademark or registered trademark of Epic Games, Inc. in the United States of America and elsewhere.

Unreal® Engine, Copyright 1998 – 2026, Epic Games, Inc. All rights reserved.

The cave material `M_URockA` references the `T_Rock_Smooth_Granite_D` and `T_Detail_Rocky_N` textures from Unreal Starter Content. The build resolves those references from the user's licensed installation. Epic's terms apply to Unreal Engine and Starter Content. [Unreal Engine EULA](https://www.unrealengine.com/eula/unreal)

## License scope

The Apache license above covers the upstream cave geometry. HoloOcean and Epic license their respective components under their own terms. This repository's original scripts, scenarios, documentation and measurements have no separate reuse license at this time.
