"""Run with UE5.3's PythonScript commandlet. CAVE_STL selects a binary STL in raw source units."""

import os
from pathlib import Path
import struct

import unreal as ue


ASSET_ROOT = "/Game/CaveWorld"
MAP = ASSET_ROOT + "/UuvCave"
HEADLIGHTS_MAP = ASSET_ROOT + "/UuvCaveHeadlights"
EXPLORE_MAP = ASSET_ROOT + "/UuvCaveExplore"
MESH = ASSET_ROOT + "/SM_UuvCave"
MATERIAL = ASSET_ROOT + "/M_URockA"
TRIANGLE = struct.Struct("<12fH")


def read_cave(stl):
    # Gazebo's model.sdf applies scale (5, 5, 5) and position (0, 0, -40) m.
    # UE uses centimeters and a left-handed axis system. Clockwise front faces
    # in UE preserve the STL's front side after reflecting Y.
    vertices, triangles, indices, edge_uses = [], [], {}, {}
    with stl.open("rb") as mesh_file:
        mesh_file.seek(80)
        face_count, = struct.unpack("<I", mesh_file.read(4))
        if stl.stat().st_size != 84 + TRIANGLE.size * face_count:
            raise ValueError(f"Expected a binary STL with {face_count} faces")
        for record in TRIANGLE.iter_unpack(mesh_file.read()):
            face = []
            for start in (3, 6, 9):
                point = record[start:start + 3]
                if point not in indices:
                    indices[point] = len(vertices)
                    x, y, z = point
                    vertices.append(ue.Vector(500*x, -500*y, 500*z - 4000))
                face.append(indices[point])
            edges = [tuple(sorted((face[i], face[(i + 1) % 3]))) for i in range(3)]
            if any(edge_uses.get(edge, 0) >= 2 for edge in edges):
                # Preserve a non-manifold STL face as a separate triangle in
                # the same physical location (DynamicMesh requires manifold edges).
                start = len(vertices)
                vertices.extend([vertices[index] for index in face])
                face = [start, start + 1, start + 2]
            else:
                for edge in edges:
                    edge_uses[edge] = edge_uses.get(edge, 0) + 1
            triangles.append(ue.IntVector(*face))
    buffers = ue.GeometryScriptSimpleMeshBuffers()
    buffers.vertices = vertices
    buffers.uv0 = [ue.Vector2D((p.x + 0.37*p.z)/500, (p.y + 0.71*p.z)/500) for p in vertices]
    buffers.triangles = triangles
    mesh = ue.DynamicMesh()
    ue.GeometryScript_MeshEdits.append_buffers_to_mesh(mesh, buffers)
    if mesh.get_triangle_count() != face_count:
        raise ValueError(f"Unreal accepted {mesh.get_triangle_count()} of {face_count} faces")
    return mesh


def rock_material():
    if ue.EditorAssetLibrary.does_asset_exist(MATERIAL):
        material = ue.EditorAssetLibrary.load_asset(MATERIAL)
    else:
        tools = ue.AssetToolsHelpers.get_asset_tools()
        material = tools.create_asset("M_URockA", ASSET_ROOT, ue.Material, ue.MaterialFactoryNew())
    material.set_editor_property("two_sided", True)
    edit = ue.MaterialEditingLibrary
    edit.delete_all_material_expressions(material)
    size = edit.create_material_expression(material, ue.MaterialExpressionConstant3Vector, -480, 40)
    size.set_editor_property("constant", ue.LinearColor(225, 225, 225, 1))
    for row, (prop, name, function_name, sampler) in enumerate((
        (ue.MaterialProperty.MP_BASE_COLOR, "T_Rock_Smooth_Granite_D", "WorldAlignedTexture",
         ue.MaterialSamplerType.SAMPLERTYPE_COLOR),
        (ue.MaterialProperty.MP_NORMAL, "T_Detail_Rocky_N", "WorldAlignedNormal",
         ue.MaterialSamplerType.SAMPLERTYPE_NORMAL),
    )):
        tex = edit.create_material_expression(material, ue.MaterialExpressionTextureObject, -480, 200 + 300*row)
        tex.set_editor_property("texture", ue.EditorAssetLibrary.load_asset("/Game/StarterContent/Textures/" + name))
        tex.set_editor_property("sampler_type", sampler)
        project = edit.create_material_expression(material, ue.MaterialExpressionMaterialFunctionCall, -150, 300*row)
        function_path = f"/Engine/Functions/Engine_MaterialFunctions01/Texturing/{function_name}.{function_name}"
        function = ue.load_object(None, function_path)
        if not project.set_material_function(function):
            raise RuntimeError(f"Could not configure {function_name}")
        inputs = edit.get_material_expression_input_names(project)
        texture_input = next(n for n in inputs if n.startswith("TextureObject"))
        size_input = next(n for n in inputs if n.startswith("TextureSize"))
        if not (edit.connect_material_expressions(tex, "", project, texture_input)
                and edit.connect_material_expressions(size, "", project, size_input)
                and edit.connect_material_property(project, "XYZ Texture", prop)):
            raise RuntimeError(f"Could not connect the rock material to {function_name}")
    rough = edit.create_material_expression(material, ue.MaterialExpressionConstant, -150, 650)
    rough.set_editor_property("r", 0.92)
    edit.connect_material_property(rough, "", ue.MaterialProperty.MP_ROUGHNESS)
    edit.recompile_material(material)
    ue.EditorAssetLibrary.save_loaded_asset(material)
    return material


def static_mesh(dynamic, material):
    if not ue.EditorAssetLibrary.does_asset_exist(MESH):
        options = ue.GeometryScriptCreateNewStaticMeshAssetOptions()
        options.enable_recompute_normals = True
        options.enable_recompute_tangents = True
        options.enable_collision = True
        options.collision_mode = ue.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE
        mesh, outcome = ue.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(
            dynamic, MESH, options
        )
    else:
        mesh = ue.EditorAssetLibrary.load_asset(MESH)
        options = ue.GeometryScriptCopyMeshToAssetOptions()
        options.enable_recompute_normals = True
        options.enable_recompute_tangents = True
        _, outcome = ue.GeometryScript_AssetUtils.copy_mesh_to_static_mesh(
            dynamic, mesh, options, ue.GeometryScriptMeshWriteLOD()
        )
    if outcome != ue.GeometryScriptOutcomePins.SUCCESS or mesh is None:
        raise RuntimeError(f"Could not write cave mesh: {outcome}")
    mesh.set_material(0, material)
    body = mesh.get_editor_property("body_setup")
    body.set_editor_property("collision_trace_flag", ue.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    body.set_editor_property("double_sided_geometry", True)
    if not ue.EditorAssetLibrary.save_loaded_asset(mesh, only_if_is_dirty=False):
        raise RuntimeError("Could not save cave mesh")
    return mesh


def build():
    stl = Path(os.environ.get("CAVE_STL", Path(__file__).resolve().parent / ".mesh-cache" / "seabed-110k.stl"))
    geometry = read_cave(stl)
    material = rock_material()
    mesh = static_mesh(geometry, material)
    level = ue.get_editor_subsystem(ue.LevelEditorSubsystem)
    if ue.EditorAssetLibrary.does_asset_exist(MAP):
        if not level.load_level(MAP):
            raise RuntimeError("Could not load existing cave level")
    elif not level.new_level(MAP):
        raise RuntimeError("Could not create cave level")
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    named = {a.get_actor_label(): a for a in actors.get_all_level_actors()}

    def place(label, cls, xyz):
        if label in named:
            return named[label]
        actor = actors.spawn_actor_from_class(cls, ue.Vector(*xyz))
        actor.set_actor_label(label)
        return actor

    cave = place("UUV Karst Cave", ue.StaticMeshActor, (0, 0, 0))
    component = cave.static_mesh_component
    component.set_static_mesh(mesh)
    component.set_collision_profile_name("BlockAll")
    component.set_mobility(ue.ComponentMobility.STATIC)
    place("Cave Player Start", ue.PlayerStart, (0, 0, 200))
    sun = place("Cave Daylight", ue.DirectionalLight, (0, 0, 1000))
    sun.set_actor_rotation(ue.Rotator(roll=0, pitch=-58, yaw=-30), False)
    sun_component = sun.get_component_by_class(ue.DirectionalLightComponent)
    sun_component.set_mobility(ue.ComponentMobility.MOVABLE)
    sun_component.set_intensity(2.5)
    sun_component.set_light_color(ue.LinearColor(0.55, 0.75, 0.83, 1))
    fog = place("Underwater Haze", ue.ExponentialHeightFog, (0, 0, 0))
    fog_component = fog.get_component_by_class(ue.ExponentialHeightFogComponent)
    fog_component.set_fog_density(0.012)
    fog_component.set_fog_inscattering_color(ue.LinearColor(0.025, 0.075, 0.095, 1))
    # AgentFollower queries this actor every tick, including inside the cave.
    weather_class = ue.EditorAssetLibrary.load_blueprint_class("/Game/WeatherContent/BP_WeatherManager")
    weather = place("Cave Weather", weather_class, (0, 0, 0))
    weather.set_is_rainy(False)
    weather.set_actor_enable_collision(False)
    # The vehicle Blueprint looks up this specific manager when applying the
    # scene's flashlight settings to its four existing spotlights.
    flash_class = ue.EditorAssetLibrary.load_blueprint_class("/Game/HolodeckContent/Agents/FlashlightManager")
    manager = place("Vehicle Light Manager", flash_class, (0, 0, 0))
    manager.set_actor_enable_collision(False)
    # These local fill lights illuminate the hull seen from behind the vehicle.
    # Each lacks collision geometry and has a finite radius in the survey passage.
    for station, xyz in [
        ("Upper", (-1050, 5670, -2790)),
        ("Middle", (-100, 5680, -3690)),
        ("Lower", (820, 5670, -4450)),
    ]:
        lamp = place("Cave Survey Fill " + station, ue.PointLight, xyz)
        lamp.set_actor_enable_collision(False)
        light = lamp.get_component_by_class(ue.PointLightComponent)
        light.set_mobility(ue.ComponentMobility.MOVABLE)
        light.set_intensity_units(ue.LightUnits.LUMENS)
        light.set_intensity(1700)
        light.set_light_color(ue.LinearColor(0.63, 0.83, 0.94, 1))
        light.set_source_radius(25)
        light.set_attenuation_radius(1400)
    if not level.save_current_level():
        raise RuntimeError("Could not save cave level")
    ue.log(f"CAVE_BUILD_OK {MAP}: {geometry.get_triangle_count()} triangles from {stl}")


def build_headlights_map():
    # Load the saved cave into an untitled world. All geometry, materials, and
    # manager actors come from the same template as the illuminated demo.
    source = Path(ue.Paths.project_content_dir()) / "CaveWorld" / "UuvCave.umap"
    world = ue.EditorLoadingAndSavingUtils.new_map_from_template(str(source.resolve()), False)
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    named = {a.get_actor_label(): a for a in actors.get_all_level_actors()}
    fixed = ["Cave Daylight", "Cave Survey Fill Upper", "Cave Survey Fill Middle", "Cave Survey Fill Lower"]
    if not world or any(name not in named for name in [*fixed, "UUV Karst Cave", "Vehicle Light Manager"]):
        raise RuntimeError("Could not load the cave template and its expected actors")
    if not actors.destroy_actors([named[name] for name in fixed]):
        raise RuntimeError("Could not remove the fixed cave lights")
    remaining = [a.get_actor_label() for a in actors.get_all_level_actors()
                 if a.get_component_by_class(ue.LightComponentBase)]
    if remaining:
        raise RuntimeError(f"Unexpected light sources in the headlights-only map: {remaining}")
    if not ue.EditorLoadingAndSavingUtils.save_map(world, HEADLIGHTS_MAP):
        raise RuntimeError(f"Could not save {HEADLIGHTS_MAP}")
    ue.log(f"CAVE_HEADLIGHTS_OK {HEADLIGHTS_MAP}: zero fixed lights")


def build_explore_map():
    source = Path(ue.Paths.project_content_dir()) / "CaveWorld" / "UuvCaveHeadlights.umap"
    world = ue.EditorLoadingAndSavingUtils.new_map_from_template(str(source.resolve()), False)
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    named = {a.get_actor_label(): a for a in actors.get_all_level_actors()}
    if not world or "UUV Karst Cave" not in named:
        raise RuntimeError("Could not load the cave as the explorer template")
    if not actors.destroy_actors([named["Cave Weather"], named["Vehicle Light Manager"]]):
        raise RuntimeError("Could not remove simulator managers from the explorer")
    world.get_world_settings().set_editor_property("default_game_mode", ue.GameModeBase)

    spawn = ue.Vector(-900, 5500, -2950)
    heading = ue.Rotator(roll=0, pitch=-28, yaw=0)
    player_start = named["Cave Player Start"]
    player_start.set_actor_location_and_rotation(spawn, heading, False, True)
    pawn = actors.spawn_actor_from_class(ue.DefaultPawn, spawn, heading)
    pawn.set_actor_label("Cave Explorer")
    pawn.set_editor_property("auto_possess_player", ue.AutoReceiveInput.PLAYER0)
    pawn.set_editor_property("use_controller_rotation_pitch", True)
    pawn.set_editor_property("use_controller_rotation_yaw", True)
    pawn.get_component_by_class(ue.FloatingPawnMovement).set_editor_property("max_speed", 250)
    # Native sphere collision remains on the root, independent of the mesh.
    pawn.get_component_by_class(ue.StaticMeshComponent).set_static_mesh(None)

    lamp = actors.spawn_actor_from_class(ue.SpotLight, spawn, heading)
    lamp.set_actor_label("Explorer Headlamp")
    light = lamp.get_component_by_class(ue.SpotLightComponent)
    light.set_mobility(ue.ComponentMobility.MOVABLE)
    light.set_intensity_units(ue.LightUnits.LUMENS)
    light.set_intensity(5000)
    light.set_inner_cone_angle(23)
    light.set_outer_cone_angle(50)
    light.set_attenuation_radius(3500)
    snap = ue.AttachmentRule.SNAP_TO_TARGET
    if not lamp.attach_to_actor(pawn, "", snap, snap, snap, False):
        raise RuntimeError("Could not attach the cave explorer's lamp")
    lamp.set_actor_relative_location(ue.Vector(10, 0, 0), False, True)
    if not ue.EditorLoadingAndSavingUtils.save_map(world, EXPLORE_MAP):
        raise RuntimeError(f"Could not save {EXPLORE_MAP}")
    ue.log(f"CAVE_EXPLORE_OK {EXPLORE_MAP}")


if __name__ == "__main__":
    build()
    build_headlights_map()
    build_explore_map()
