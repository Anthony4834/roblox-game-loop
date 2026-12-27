"""Shared literal DSL parser and fixed headless Blender driver. No user imports or paths."""
import ast
import json
import math
import re
from pathlib import Path

OUTPUT = ("master.blend", "export.glb", "model.glb", "colours.png", "front.png", "side.png", "top.png",
          "paint-left.png", "paint-right.png", "inspection.json")


def recipe(source):
    def require(ok):
        if not ok:
            raise ValueError("recipe_syntax")

    def vector(v):
        return type(v) is list and len(v) == 3 and all(type(x) in (int, float) and abs(x) < 10000 for x in v)

    require(0 < len(source) <= 524288)
    tree = ast.parse(source)
    require(0 < len(tree.body) <= 2000)
    names = set()
    for node in tree.body:
        require(isinstance(node, ast.Expr) and isinstance(node.value, ast.Call))
        call = node.value
        require(isinstance(call.func, ast.Name) and call.func.id in ("box", "sphere", "cylinder", "mesh", "cage", "lathe", "shot")
                and len(call.args) in ((4, 5) if call.func.id in ("box", "sphere", "cylinder") else (4,))
                and not call.keywords)
        name, a, b, color, *turn = [ast.literal_eval(v) for v in call.args]
        shot = call.func.id == "shot"
        require(re.fullmatch("icon|thumb-[a-z0-9-]{1,20}" if shot else "[A-Za-z][A-Za-z0-9_-]{0,40}", name)
                and (shot, name) not in names and all(vector(v) for v in turn))
        names.add((shot, name))
        require(re.fullmatch("#[a-fA-F0-9]{6}", color))
        if call.func.id == "mesh":
            require(type(a) is list and type(b) is list and a and b and all(vector(v) for v in a))
            require(all(type(face) is list and 3 <= len(face) <= 8 and len(set(face)) == len(face)
                        and all(type(i) is int and 0 <= i < len(a) for i in face) for face in b))
        elif call.func.id == "cage":
            # A smooth solid. Only quads, so its highlights run clean. A tight pair of loops holds an edge.
            require(type(a) is list and type(b) is list and a and b and all(vector(v) for v in a))
            require(all(type(face) is list and len(face) == 4 == len(set(face))
                        and all(type(i) is int and 0 <= i < len(a) for i in face) for face in b))
        elif call.func.id == "lathe":
            # A smooth round solid standing on z, drawn as [radius, height] from its lower end to its upper one.
            require(vector(a) and type(b) is list and 2 <= len(b) <= 200)
            require(all(type(p) is list and len(p) == 2 and all(type(x) in (int, float) for x in p)
                        and .0001 < p[0] < 10000 and abs(p[1]) < 10000 for p in b))
        elif shot:
            require(vector(a) and vector(b) and a != b)
        else:
            require(vector(a) and vector(b) and min(b) > .0001)
        # Rebuild each call exclusively from literal values. No AST provided by the artist is compiled.
        yield call.func.id, [name, a, b, color, *turn]


def one(bpy, directory):
    """The same model as one mesh with one picture of its colours. That is what the game can show."""
    import bmesh
    dep, whole, colours = bpy.context.evaluated_depsgraph_get(), bmesh.new(), []
    slot = whole.loops.layers.uv.new("UV")
    for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
        shade = tuple(o.data.materials[0].diffuse_color)
        if shade not in colours:
            colours.append(shade)
        k, start = colours.index(shade), len(whole.faces)
        data = bpy.data.meshes.new_from_object(o.evaluated_get(dep))
        data.transform(o.matrix_world)
        whole.from_mesh(data)
        whole.faces.ensure_lookup_table()
        for face in whole.faces[start:]:
            for corner in face.loops:
                corner[slot].uv = ((k % 16+.5)/16, 1-(k//16+.5)/16)
    if len(colours) > 256:
        raise ValueError("more than 256 colours")
    bmesh.ops.triangulate(whole, faces=whole.faces)
    data = bpy.data.meshes.new("Model")
    whole.to_mesh(data)
    middle = [(min(v.co[i] for v in data.vertices)+max(v.co[i] for v in data.vertices))/2 for i in range(3)]
    for v in data.vertices:
        v.co = [c-m for c, m in zip(v.co, middle)]
    model = bpy.data.objects.new("Model", data)
    bpy.context.scene.collection.objects.link(model)
    bpy.ops.object.select_all(action="DESELECT")
    model.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(directory/"model.glb"), export_format="GLB", use_selection=True)
    picture = bpy.data.images.new("Colours", 64, 64)
    pixels = []
    for y in range(64):
        for x in range(64):
            k = (15-y//4)*16+x//4
            shade = colours[k] if k < len(colours) else (1, 1, 1, 1)
            pixels += [c**(1/2.2) for c in shade[:3]]+[1.]
    picture.pixels = pixels
    picture.filepath_raw, picture.file_format = str(directory/"colours.png"), "PNG"
    picture.save()


def turned(at, profile, half=3):
    """The all-quad cage of a lathe: rings of 8 x half points, and a grid of quads over each end."""
    n, points, quads = 8*half, [], []
    for r, z in profile:
        points += [[at[0]+r*math.cos(2*math.pi*i/n), at[1]+r*math.sin(2*math.pi*i/n), at[2]+z] for i in range(n)]
    for j in range(len(profile)-1):
        quads += [[j*n+i, j*n+(i+1) % n, (j+1)*n+(i+1) % n, (j+1)*n+i] for i in range(n)]
    for top in (0, 1):
        r, z = profile[-1 if top else 0]
        first, grid = (len(profile)-1)*n if top else 0, {}
        for x in range(-half, half+1):
            for y in range(-half, half+1):
                m = max(abs(x), abs(y))
                step = 0 if not m else ((x+m) if y == -m else (3*m+y) if x == m else (5*m-x) if y == m else (7*m-y)) % (8*m)
                if m == half:
                    grid[x, y] = first+step
                else:
                    turn = math.pi*step/(4*m) if m else 0
                    grid[x, y] = len(points)
                    points.append([at[0]+r*m/half*math.cos(turn), at[1]+r*m/half*math.sin(turn), at[2]+z])
        for x in range(-half, half):
            for y in range(-half, half):
                q = [grid[x, y], grid[x+1, y], grid[x+1, y+1], grid[x, y+1]]
                quads.append(q if top else q[::-1])
    return points, quads


def run():
    import bpy
    import sys
    from mathutils import Vector

    directory = Path.cwd()
    assert not bpy.app.online_access
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    shots = []
    for kind, (name, a, b, color, *turn) in recipe((directory/"make.py").read_text("utf8")):
        shade = [pow(int(color[i:i+2], 16)/255, 2.2) for i in (1,3,5)] + [1.]
        if kind == "shot":
            shots.append((name, Vector(a), Vector(b), shade[:3]))
            continue
        if kind == "lathe":
            kind, (a, b) = "cage", turned(a, b)
        if kind in ("mesh", "cage"):
            data = bpy.data.meshes.new(name)
            data.from_pydata(a, [], b)
            if data.validate():
                raise ValueError("invalid topology")
            obj = bpy.data.objects.new(name, data)
            scene.collection.objects.link(obj)
            if kind == "cage":
                data.polygons.foreach_set("use_smooth", [True]*len(data.polygons))
                smooth = obj.modifiers.new("Catmull-Clark", "SUBSURF")
                smooth.levels = smooth.render_levels = 1 if len(b) > 400 else 2
        else:
            if kind == "box":
                bpy.ops.mesh.primitive_cube_add(location=a)
            elif kind == "sphere":
                bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, location=a)
            else:
                bpy.ops.mesh.primitive_cylinder_add(vertices=32, location=a)
            obj = bpy.context.object
            obj.name = name
            obj.dimensions = b
            if turn:
                obj.rotation_euler = [math.radians(x) for x in turn[0]]
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
            if kind == "sphere":
                bpy.ops.object.shade_smooth()
        material = bpy.data.materials.new(name)
        material.diffuse_color = shade
        material.use_nodes = True  # The export takes its colour from the shader, not from the viewport
        next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = shade
        obj.data.materials.append(material)
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(directory/"master.blend"))
    bpy.ops.export_scene.gltf(filepath=str(directory/"export.glb"), export_format="GLB", export_cameras=False,
                              export_apply=True)
    one(bpy, directory)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(directory/"export.glb"))
    scene = bpy.context.scene
    meshes = [x for x in scene.objects if x.type == "MESH"]
    for material in bpy.data.materials:
        shader = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if shader:
            material.diffuse_color = shader.inputs["Base Color"].default_value
    points = [o.matrix_world @ Vector(p) for o in meshes for p in o.bound_box]
    lo, hi = (Vector([fn(p[k] for p in points) for k in range(3)]) for fn in (min,max))
    center, size = (lo+hi)/2, (hi-lo).length
    assert size > 0
    camera = bpy.data.cameras.new("Inspection")
    camera.type, camera.ortho_scale = "ORTHO", 1.04*size
    camera.clip_start, camera.clip_end = .00001, 10*size
    scene.camera = bpy.data.objects.new("Inspection", camera)
    scene.collection.objects.link(scene.camera)
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("White")
    scene.world.color = (1,1,1)
    shading = scene.display.shading
    shading.show_shadows = shading.show_cavity = False
    shading.background_type = "WORLD"
    shading.light, shading.color_type = "FLAT", "MATERIAL"
    for name, direction in zip(OUTPUT[4:9], [(0,-1,0),(1,0,0),(0,0,1),(-1,-2,.65),(1,-2,.65)]):
        if name.startswith("paint"):
            shading.light, shading.color_type = "MATCAP", "SINGLE"
            shading.studio_light = "metal_carpaint.exr"
            shading.single_color = (1,1,1)
            shading.show_specular_highlight = True
            assert shading.studio_light == "metal_carpaint.exr"
        delta = Vector(direction).normalized()*size*3
        scene.camera.location = center+delta
        scene.camera.rotation_euler = (-delta).to_track_quat("-Z","Y").to_euler()
        scene.render.filepath = str(directory/name)
        bpy.ops.render.render(write_still=True)
    matcap = shading.studio_light
    camera.type, camera.lens = "PERSP", 50
    camera.clip_start, camera.clip_end = .01, 20*size
    shading.light, shading.color_type = "STUDIO", "MATERIAL"
    shading.studio_light = "Default"
    scene.view_settings.exposure = .8  # The studio light alone is dim for a store picture
    shading.show_shadows = shading.show_cavity = shading.show_object_outline = True
    for name, eye, target, back in shots:
        scene.render.resolution_x, scene.render.resolution_y = (512, 512) if name == "icon" else (1920, 1080)
        scene.world.color = [x/2**.8 for x in back]
        scene.camera.location = eye
        scene.camera.rotation_euler = (target-eye).to_track_quat("-Z","Y").to_euler()
        scene.render.filepath = str(directory/("shot-"+name+".png"))
        bpy.ops.render.render(write_still=True)
    report = dict(triangles=sum(len(o.data.loop_triangles) for o in meshes),
                  meshes=len(meshes), dimensions=list(hi-lo), matcap=matcap)
    (directory/"inspection.json").write_text(json.dumps(report), "utf8")


if __name__ == "__main__":
    run()
