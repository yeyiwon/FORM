"""FORM background render worker. Run only from Blender via studio_cli.py."""

import bpy
import json, sys, math, re
from pathlib import Path
import numpy as np
from mathutils import Vector, Matrix

job = Path(sys.argv[sys.argv.index("--") + 1])
cam = json.loads((job / "camera.json").read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.render.resolution_x = cam["width"]
scene.render.resolution_y = cam["height"]
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.filepath = str(job / "render.png")
scene.cycles.samples = cam["samples"]
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.cycles.max_bounces = 10
scene.cycles.diffuse_bounces = 7
scene.cycles.sample_clamp_indirect = 6
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.018
scene.cycles.seed = 7431
scene.view_settings.view_transform = "AgX"
scene.view_settings.exposure = cam.get("ev", -0.35)
scene.view_settings.look = "AgX - Medium High Contrast"
backend = "CPU"
if cam.get("device") != "cpu":
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for mode in ["METAL", "OPTIX", "CUDA", "HIP", "ONEAPI"]:
        try:
            prefs.compute_device_type = mode
            prefs.get_devices()
            if not any(d.type == mode for d in prefs.devices):
                continue
            for dev in prefs.devices:
                dev.use = dev.type == mode
            scene.cycles.device = "GPU"
            backend = mode
            break
        except (TypeError, RuntimeError):
            continue
print("FORM device", backend, flush=True)


def add(obj):
    scene.collection.objects.link(obj)
    return obj


def vec(p):
    return Vector((p[0], -p[2], p[1]))


data = bpy.data.cameras.new("FORM")
data.sensor_fit = "VERTICAL"
data.sensor_height = 24
data.lens = 12 / math.tan(math.radians(cam["fov"]) / 2)
data.clip_start = 0.01
data.clip_end = 10000
camera = add(bpy.data.objects.new("Camera", data))
scene.camera = camera
r, f = vec(cam["right"]).normalized(), vec(cam["forward"]).normalized()
camera.matrix_world = Matrix((r, r.cross(f).normalized(), -f)).transposed().to_4x4()
camera.location = vec(cam["eye"])
world = scene.world = bpy.data.worlds.new("Day")
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
bg.inputs[0].default_value = (0.72, 0.84, 1, 1)
bg.inputs[1].default_value = 5.8 * cam["day"]
sun = bpy.data.lights.new("Sun", "SUN")
sun.energy = 9 * cam["day"]
sun.angle = 0.045
sun.color = (1, 0.87, 0.68)
add(bpy.data.objects.new("Sun", sun)).rotation_euler = (
    Vector((1, 0.13, -0.09)).to_track_quat("-Z", "Y").to_euler()
)

tri = np.memmap(job / "tri2", dtype="<f4", mode="r").reshape(-1, 16)


# An SKP can encode both sides of the same face as two coincident triangles.
# Keep the painted triangle when its exact opposite has only the style default.
def painted_faces(tri, materials):
    blank = np.array([not m["name"] and not m["image"] for m in materials])
    ids = tri[:, 15].astype(np.int32)
    candidates = np.where(blank[ids])[0]
    if not len(candidates):
        return tri

    def keys(rows):
        p = rows[:, :9].copy().reshape(-1, 3, 3)
        p[p == 0] = 0
        k = p.view("V12").reshape(-1, 3)
        k.sort(axis=1)
        return k.view("V36").ravel()

    targets = np.unique(keys(tri[candidates]))
    found = np.zeros(len(targets), bool)
    for offset in range(0, len(tri), 100000):
        block = tri[offset : offset + 100000]
        painted = block[~blank[ids[offset : offset + 100000]]]
        k = keys(painted)
        idx = np.minimum(np.searchsorted(targets, k), len(targets) - 1)
        found[idx[targets[idx] == k]] = True
    keep = np.ones(len(tri), bool)
    keep[candidates] = ~found[np.searchsorted(targets, keys(tri[candidates]))]
    return tri[keep]


materials = json.loads((job / "materials.json").read_text())
tri = painted_faces(tri, materials)
mesh = bpy.data.meshes.new("Model")
obj = add(bpy.data.objects.new("Model", mesh))
n = len(tri)
mesh.vertices.add(n * 3)
mesh.vertices.foreach_set("co", tri[:, :9].flatten())
mesh.loops.add(n * 3)
mesh.loops.foreach_set("vertex_index", np.arange(n * 3, dtype=np.int32))
mesh.polygons.add(n)
mesh.polygons.foreach_set("loop_start", np.arange(0, n * 3, 3, dtype=np.int32))
mesh.update(calc_edges=True)
uv = tri[:, 9:15].copy().reshape(-1, 2)
uv[:, 1] = 1 - uv[:, 1]
mesh.uv_layers.new(do_init=False).data.foreach_set("uv", uv.ravel())
del uv


def classify(name):
    for kind, keys in (
        (
            "print",
            "cover|book|poster|signage|print|letter|text(?!ure)|logo|책|표지|간판|문자|글자|로고|포스터",
        ),
        ("light", "조명|발광|등기구|light panel|emissive|luminaire|lamp|led panel"),
        ("glass", "glass|유리"),
        ("wood", "birch|oak|wood|timber|maple|walnut|veneer|오크|자작|목재|나무|원목"),
        ("metal", "steel|aluminium|aluminum|metal|chrome|gold|brass|금속|스텐|골드"),
        ("tile", "tile|stone|marble|타일|석재|대리석"),
        ("ceiling", "ceiling|천장|천정"),
    ):
        if re.search(keys, name, re.I):
            return kind
    return "base"


counts = {}
for i, m in enumerate(materials):
    kind = classify(m["name"])
    counts[kind] = counts.get(kind, 0) + 1
    mat = bpy.data.materials.new(str(i))
    mesh.materials.append(mat)
    mat.use_nodes = True
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    inp = shader.inputs
    base = m["color"]
    inp["Base Color"].default_value = (*base[:3], 1)
    inp["Roughness"].default_value = {
        "wood": 0.44,
        "metal": 0.29,
        "tile": 0.33,
        "ceiling": 0.87,
        "print": 0.6,
    }.get(kind, 0.59)
    if m["image"]:
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(job / m["image"]), check_existing=True)
        link(tex.outputs[0], inp["Base Color"])
        link(tex.outputs["Alpha"], inp["Alpha"])
    if kind == "glass" or base[3] < 0.4:
        glass = nodes.new("ShaderNodeBsdfTransparent")
        link(glass.outputs[0], nodes.get("Material Output").inputs[0])
    elif kind == "light":
        inp["Emission Color"].default_value = (1, 0.926, 0.81, 1)
        inp["Emission Strength"].default_value = 9 * cam["lamps"]
    elif kind == "metal":
        inp["Metallic"].default_value = 0.83
    elif kind in ("wood", "tile", "ceiling") and not m["image"]:
        coords = nodes.new("ShaderNodeTexCoord")
        mapping = nodes.new("ShaderNodeVectorMath")
        mapping.operation = "MULTIPLY"
        mapping.inputs[1].default_value = (
            (4, 105, 93) if kind == "wood" else (130, 130, 130)
        )
        link(coords.outputs["Object"], mapping.inputs[0])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1.8
        noise.inputs["Detail"].default_value = 4
        link(mapping.outputs[0], noise.inputs[0])
        ramp = nodes.new("ShaderNodeValToRGB")
        spread = 0.45 if kind == "wood" else 0.065
        for e, scale in zip(ramp.color_ramp.elements, [1 - spread, 1 + spread]):
            e.color = (*[c * scale for c in base[:3]], 1)
        link(noise.outputs["Fac"], ramp.inputs[0])
        link(ramp.outputs[0], inp["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.14
        bump.inputs["Distance"].default_value = 0.00045
        link(noise.outputs["Fac"], bump.inputs["Height"])
        link(bump.outputs[0], inp["Normal"])
    if (
        kind in ("wood", "tile", "base", "ceiling")
        and not m["image"]
        and base[3] >= 0.4
    ):
        # Modulate the existing material, never displace the underlying vertices.
        ao = nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 4
        ao.inputs["Distance"].default_value = 0.34
        blend = nodes.new("ShaderNodeMixRGB")
        blend.blend_type = "MULTIPLY"
        blend.inputs[0].default_value = 0.58
        if inp["Base Color"].is_linked:
            link(inp["Base Color"].links[0].from_socket, blend.inputs[1])
        else:
            blend.inputs[1].default_value = (*base[:3], 1)
        link(ao.outputs["Color"], blend.inputs[2])
        link(blend.outputs[0], inp["Base Color"])
        if kind == "wood":
            inp["Coat Weight"].default_value = 0.19
            inp["Coat Roughness"].default_value = 0.25
            bevel = nodes.new("ShaderNodeBevel")
            bevel.samples = 4
            bevel.inputs["Radius"].default_value = 0.0014
            if inp["Normal"].is_linked:
                link(inp["Normal"].links[0].from_socket, bevel.inputs["Normal"])
            link(bevel.outputs[0], inp["Normal"])
mesh.polygons.foreach_set("material_index", tri[:, 15].astype(np.int32))
mesh.update()
print("FORM triangles", n, counts, flush=True)
bpy.ops.render.render(write_still=True)
(job / "report.json").write_text(
    json.dumps(dict(device=backend, triangles=n, materials=counts), indent=2)
)
# A second, unlit pass protects legibility from denoising and tone mapping.
if counts.get("print"):
    for mat, m in zip(mesh.materials, materials):
        nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
        kind = classify(m["name"])
        if kind == "glass" or m["color"][3] < 0.4:
            continue
        if kind == "print" and m["image"]:
            emission = nodes.new("ShaderNodeEmission")
            tex = next(x for x in nodes if x.type == "TEX_IMAGE")
            link(tex.outputs[0], emission.inputs[0])
            link(emission.outputs[0], nodes.get("Material Output").inputs[0])
        else:
            link(
                nodes.new("ShaderNodeHoldout").outputs[0],
                nodes.get("Material Output").inputs[0],
            )
    scene.render.film_transparent = True
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = str(job / "ink.png")
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0
    scene.cycles.samples = min(32, cam["samples"])
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    bpy.ops.render.render(write_still=True)
