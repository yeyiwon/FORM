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
photo = "--studio-photo" in sys.argv
interior = "--interior-ceiling" in sys.argv
surfaces = Path(__file__).parent / "surfaces"
scene.cycles.samples = cam["samples"]
if photo:
    # Reuse the acceleration structure across the photo, artwork and depth
    # renders. All passes use exactly the same mesh and camera.
    scene.render.use_persistent_data = True
    scene.render.image_settings.compression = 15
    scene.cycles.pixel_filter_type = "BLACKMAN_HARRIS"
    scene.cycles.filter_width = 1.15
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.cycles.max_bounces = 10
scene.cycles.diffuse_bounces = 7
scene.cycles.sample_clamp_indirect = 6
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.009 if photo else 0.018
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

SKY_HORIZON = (0.80, 0.96, 1.13, 1)
SKY_ZENITH = (0.10, 0.26, 0.48, 1)
# Hold the view through the glass below white, as a photographer would. Only the
# directly visible sky is dimmed; the light it casts and reflects is not.
SKY_SEEN = 0.3


def window_sky():
    """Clear-sky gradient whose light on the room equals the flat sky it replaces."""
    nodes, link = world.node_tree.nodes, world.node_tree.links.new

    def node_math(op, a, b):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for socket, value in zip(node.inputs, (a, b)):
            if isinstance(value, (int, float)):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[0]

    xyz = nodes.new("ShaderNodeSeparateXYZ")
    link(nodes.new("ShaderNodeTexCoord").outputs["Generated"], xyz.inputs[0])
    # ISO 15469 clear-sky gradation. Below the horizon stays plain haze: the
    # SKP has no scenery there and none is invented.
    height = node_math("MAXIMUM", xyz.outputs["Z"], 0.001)
    zenith = node_math("EXPONENT", node_math("DIVIDE", -0.32, height), 0)
    mix = nodes.new("ShaderNodeMixRGB")
    link(zenith, mix.inputs[0])
    # Together these keep the flat sky's irradiance and colour on a window.
    mix.inputs[1].default_value = SKY_HORIZON
    mix.inputs[2].default_value = SKY_ZENITH
    link(mix.outputs[0], bg.inputs[0])
    camera_ray = nodes.new("ShaderNodeLightPath").outputs["Is Camera Ray"]
    power = bg.inputs[1].default_value
    link(
        node_math("ADD", node_math("MULTIPLY", camera_ray, power * (SKY_SEEN - 1)), power),
        bg.inputs[1],
    )


if photo:
    # Light enters through the glazed wall. Keep the source emissive mesh intact.
    # Diffuse the direct beam at the glazing without changing camera EV.
    sun.energy = (10.5 if interior else 16) * cam["day"]
    sun.angle = 0.085 if interior else 0.045
    sun.color = (1, 0.89, 0.74)
    bpy.data.objects["Sun"].rotation_euler = (
        Vector(cam.get("sun_direction", (-0.24, 1, -0.29)))
        .to_track_quat("-Z", "Y")
        .to_euler()
    )
    bg.inputs[0].default_value = (0.66, 0.82, 1, 1)
    bg.inputs[1].default_value = (5.2 if interior else 6.1) * cam["day"]
    scene.view_settings.exposure -= 0.25 if interior else 0.12
    if interior:
        window_sky()
tri = np.memmap(job / "tri2", dtype="<f4", mode="r").reshape(-1, 16)


# An SKP can encode both sides of the same face as two coincident triangles.
# Keep the painted triangle when its exact opposite has only the style default.
def painted_faces(tri, materials):
    blank = np.array([not m["name"] and not m["image"] for m in materials])
    ids = tri[:, 15].astype(np.int32)
    candidates = np.where(blank[ids])[0]
    if not len(candidates):
        return slice(None)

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
    return keep


materials = json.loads((job / "materials.json").read_text())
if interior:
    ceiling = np.memmap(job / "ceiling.tri", dtype="<f4", mode="r").reshape(-1, 16)
    tri = np.concatenate((tri, ceiling))
keep = painted_faces(tri, materials)
if photo:
    instances = json.loads((job / "instances.json").read_text())
    rows = instances["placements"]
    if not interior:
        rows = rows[: instances["visible"]]
    # Slot zero is the background. Overflow is explicitly uneditable.
    object_ids = np.repeat(
        np.minimum(np.arange(1, len(rows) + 1), 65535),
        [item["triangles"] for item in rows],
    )
    if len(object_ids) != len(tri):
        raise ValueError("Triangle to instance mapping lost")
    object_ids = object_ids[keep].astype(np.float32) / 65535
    del rows, instances
tri = tri[keep]
del keep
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
if photo:
    attr = mesh.attributes.new("form_placement", "FLOAT", "FACE")
    attr.data.foreach_set("value", object_ids)
    del object_ids
uv = tri[:, 9:15].copy().reshape(-1, 2)
uv[:, 1] = 1 - uv[:, 1]
# A clear cover over a diffuse emitter is a hypothesis, not measured IES.
# The index is used only for already identified, untextured interior panels.
PANEL_IOR_ESTIMATE = 1.49


def panel_transmission(nodes, link):
    """Two uncoated interfaces, incoherent internal reflections, no absorption."""
    geometry = nodes.new("ShaderNodeNewGeometry")
    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    link(geometry.outputs["True Normal"], dot.inputs[0])
    link(geometry.outputs["Incoming"], dot.inputs[1])

    def math_node(op, a, b=0.0):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for socket, value in zip(node.inputs, (a, b)):
            if isinstance(value, float):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[0]

    # Handle both winding orders and clamp roundoff before Schlick's power.
    cosine = math_node("MINIMUM", math_node("ABSOLUTE", dot.outputs["Value"]), 1.0)
    f0 = ((PANEL_IOR_ESTIMATE - 1) / (PANEL_IOR_ESTIMATE + 1)) ** 2
    tail = math_node("POWER", math_node("SUBTRACT", 1.0, cosine), 5.0)
    reflectance = math_node("ADD", f0, math_node("MULTIPLY", 1.0 - f0, tail))
    return math_node(
        "DIVIDE",
        math_node("SUBTRACT", 1.0, reflectance),
        math_node("ADD", 1.0, reflectance),
    )


panels = set()
filtered_panels = set()
if photo:
    # Only untextured rectangular emitters, never painted graphics.
    for i, mat in enumerate(materials):
        if mat["image"] or not re.search(
            "조명|등기구|light panel|emissive|luminaire|led panel", mat["name"], re.I
        ):
            continue
        ids = np.where(tri[:, 15] == i)[0]
        points = tri[ids, :9].reshape(-1, 3, 3)
        span = np.ptp(points, axis=1)
        flat = (span[:, 2] < 1e-4) & (span[:, :2].min(axis=1) > 0.08)
        if not flat.any():
            continue
        coords = points[flat, :, :2] - points[flat, :, :2].min(axis=1, keepdims=True)
        extents = span[flat, None, :2]
        if not np.all((coords < 1e-4) | (coords > extents - 1e-4)):
            continue
        panels.add(i)
        uv.reshape(-1, 3, 2)[ids] = 0
        uv.reshape(-1, 3, 2)[ids[flat]] = coords / extents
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
        ("fabric", "fabric|linen|wool|upholstery|패브릭|직물|린넨"),
        ("wood", "birch|oak|wood|timber|maple|walnut|veneer|오크|자작|목재|나무|원목"),
        ("metal", "steel|aluminium|aluminum|metal|chrome|gold|brass|금속|스텐|골드"),
        ("tile", "tile|stone|marble|타일|석재|대리석"),
        ("ceiling", "ceiling|천장|천정"),
    ):
        if re.search(keys, name, re.I):
            return kind
    return "base"


# The SKP stores no gloss. Assume polished porcelain for indoor tile, not grout.
# For matt tile set this to (0.28, 0.48).
POLISHED_TILE = (0.07, 0.16)


def detail(nodes, link, inp, kind, base, polished=False):
    # Use metre-scaled, box-projected maps. Preserve the SKP finish colour.
    wood = kind == "wood"
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeVectorMath")
    mapping.operation = "MULTIPLY"
    mapping.inputs[1].default_value = (1.75, 1.28, 0.81) if wood else (1, 1, 1)
    link(coord.outputs["Object"], mapping.inputs[0])

    def texture(name):
        t = nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(
            str(surfaces / (name + ".jpg")), check_existing=True
        )
        t.image.colorspace_settings.name = "Non-Color"
        t.projection = "BOX"
        link(mapping.outputs[0], t.inputs[0])
        return t.outputs[0]

    if wood:
        grain = texture("diff")
        rough = texture("rough")
    else:

        def pores(scale):
            noise = nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = scale
            noise.inputs["Detail"].default_value = 3
            link(mapping.outputs[0], noise.inputs[0])
            return noise.outputs["Fac"]

        grain = pores(290 if kind == "ceiling" else 95)
        rough = pores(4)

    def remap(source, x, y, low, high):
        node = nodes.new("ShaderNodeMapRange")
        for i, val in enumerate((x, y, low, high), 1):
            node.inputs[i].default_value = val
        link(source, node.inputs[0])
        return node.outputs[0]

    # Average and peak of each albedo pattern below (wood: measured on diff.jpg).
    mean, peak = {
        "wood": (0.85, 1.06),
        "ceiling": (0.735, 0.92),
        "tile": (0.645, 0.72),
    }.get(kind, (0.70, 0.76))
    if wood:
        a = remap(grain, 0.04, 0.31, 0.75, 1.06)
        gloss = remap(rough, 0.05, 0.95, 0.37, 0.57)
    elif kind == "ceiling":
        a = remap(grain, 0.25, 0.75, 0.55, 0.92)
        gloss = remap(rough, 0.2, 0.8, 0.58, 0.93)
    elif kind == "tile":
        a = remap(grain, 0.24, 0.76, 0.57, 0.72)
        gloss = remap(rough, 0.2, 0.8, *(POLISHED_TILE if polished else (0.28, 0.48)))
    else:
        a = remap(grain, 0.25, 0.75, 0.64, 0.76)
        gloss = remap(rough, 0.15, 0.85, 0.29, 0.42)
    mult = nodes.new("ShaderNodeVectorMath")
    mult.operation = "SCALE"
    # Keep the average SKP reflectance. Every bounce repeats a loss here, but no
    # point of the pattern may reflect more than 95% of the light.
    gain = min(1 / mean, 0.95 / (peak * max(*base[:3], 1e-3)))
    mult.inputs[0].default_value = [x * gain for x in base[:3]]
    link(a, mult.inputs["Scale"])
    link(mult.outputs[0], inp["Base Color"])
    link(gloss, inp["Roughness"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.32 if wood else 0.24
    bump.inputs["Distance"].default_value = {
        "wood": 0.00015,
        "ceiling": 0.00025,
        "tile": 0.0001,
    }.get(kind, 0.00012)
    # A tangent-space normal's red channel is a slope, not a height map.
    link(grain, bump.inputs["Height"])
    link(bump.outputs[0], inp["Normal"])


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
    # Cap SKP whites at 85%, an ordinary bright white paint (LRV 85). Keep
    # source chromaticity and never treat a colour name as a gloss coating.
    if photo and kind == "base" and not m["image"] and min(base[:3]) > 0.8:
        scale = min(1, 0.85 / max(base[:3]))
        base = [x * scale for x in base[:3]] + [base[3]]
    inp["Base Color"].default_value = (*base[:3], 1)
    inp["Roughness"].default_value = {
        "wood": 0.44,
        "metal": 0.29,
        "tile": 0.39,
        "ceiling": 0.87,
        "print": 0.64,
        "fabric": 0.84,
    }.get(kind, 0.59)
    if photo and kind == "fabric":
        inp["Sheen Weight"].default_value = 0.18
    if m["image"]:
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(job / m["image"]), check_existing=True)
        link(tex.outputs[0], inp["Base Color"])
        link(tex.outputs["Alpha"], inp["Alpha"])
    if kind == "glass" or base[3] < 0.4:
        glass = nodes.new("ShaderNodeBsdfTransparent")
        link(glass.outputs[0], nodes.get("Material Output").inputs[0])
        if photo and kind == "glass":
            reflection = nodes.new("ShaderNodeBsdfAnisotropic")
            reflection.inputs["Roughness"].default_value = 0.028
            fresnel = nodes.new("ShaderNodeFresnel")
            fresnel.inputs["IOR"].default_value = 1.47
            mix = nodes.new("ShaderNodeMixShader")
            link(fresnel.outputs[0], mix.inputs[0])
            link(glass.outputs[0], mix.inputs[1])
            link(reflection.outputs[0], mix.inputs[2])
            link(mix.outputs[0], nodes.get("Material Output").inputs[0])
    elif kind == "light" and (
        not photo or i in panels or re.search("emissive|발광", m["name"], re.I)
    ):
        inp["Emission Color"].default_value = (1, 0.926, 0.81, 1)
        inp["Emission Strength"].default_value = (6.4 if photo else 9) * cam["lamps"]
        if i in panels:
            # Taper radiance at the housing. Do not illuminate the vertical sides.
            coords = nodes.new("ShaderNodeTexCoord")
            separate = nodes.new("ShaderNodeSeparateXYZ")
            link(coords.outputs["UV"], separate.inputs[0])

            def node_math(op, a, b):
                f = nodes.new("ShaderNodeMath")
                f.operation = op
                link(a, f.inputs[0])
                if isinstance(b, float):
                    f.inputs[1].default_value = b
                else:
                    link(b, f.inputs[1])
                return f.outputs[0]

            margins = [
                node_math(
                    "MULTIPLY",
                    axis,
                    node_math("SUBTRACT", node_math("MULTIPLY", axis, -1.0), -1.0),
                )
                for axis in list(separate.outputs)[:2]
            ]
            border = node_math(
                "MINIMUM", margins[0], node_math("MULTIPLY", margins[1], 1.65)
            )
            ramp = nodes.new("ShaderNodeMapRange")
            for j, val in enumerate(
                (0.018, 0.035, 0, (4.85 if interior else 7.8) * cam["lamps"]), 1
            ):
                ramp.inputs[j].default_value = val
            link(border, ramp.inputs[0])
            power = ramp.outputs[0]
            if interior:
                power = node_math("MULTIPLY", power, panel_transmission(nodes, link))
                filtered_panels.add(i)
            link(power, inp["Emission Strength"])
            inp["Base Color"].default_value = (0.72, 0.71, 0.68, 1)
    elif kind == "metal":
        inp["Metallic"].default_value = 1.0 if photo else 0.83
    elif photo and kind in ("wood", "tile", "ceiling", "lacquer") and not m["image"]:
        polished = (
            interior
            and re.search("tile|타일", m["name"], re.I)
            and not re.search("grout|줄눈", m["name"], re.I)
        )
        detail(nodes, link, inp, kind, base, polished)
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
        kind in ("wood", "tile", "base", "ceiling", "lacquer")
        and not m["image"]
        and base[3] >= 0.4
    ):
        # Modulate the existing material, never displace the underlying vertices.
        ao = nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 4
        ao.inputs["Distance"].default_value = 0.14 if photo else 0.34
        blend = nodes.new("ShaderNodeMixRGB")
        blend.blend_type = "MULTIPLY"
        blend.inputs[0].default_value = 0.59 if photo else 0.58
        if inp["Base Color"].is_linked:
            link(inp["Base Color"].links[0].from_socket, blend.inputs[1])
        else:
            blend.inputs[1].default_value = (*base[:3], 1)
        link(ao.outputs["Color"], blend.inputs[2])
        link(blend.outputs[0], inp["Base Color"])
        if kind in ("wood", "lacquer"):
            inp["Coat Weight"].default_value = 0.055 if kind == "wood" else 0.0
            inp["Coat Roughness"].default_value = 0.25
            bevel = nodes.new("ShaderNodeBevel")
            bevel.samples = 4
            bevel.inputs["Radius"].default_value = 0.0022 if photo else 0.0014
            if inp["Normal"].is_linked:
                link(inp["Normal"].links[0].from_socket, bevel.inputs["Normal"])
            link(bevel.outputs[0], inp["Normal"])
mesh.polygons.foreach_set("material_index", tri[:, 15].astype(np.int32))
mesh.update()
print("FORM triangles", n, counts, flush=True)


def reference_passes():
    """Inspection only. The unlit view is a projection, not SketchUp UI output."""
    print("FORM_STAGE surface", flush=True)
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.render.dither_intensity = 0
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    for mode in ("surface", "normal"):
        scene.cycles.samples = 1
        scene.cycles.filter_width = 0.04
        scene.render.image_settings.color_depth = "16"
        scene.view_settings.view_transform = "Raw"
        for socket in bg.inputs[:2]:
            for wire in socket.links:
                world.node_tree.links.remove(wire)
        bg.inputs[0].default_value = (0, 0, 0, 1)
        bg.inputs[1].default_value = 1
        world.node_tree.links.new(
            bg.outputs[0], world.node_tree.nodes.get("World Output").inputs[0]
        )
        for idx, (m, mat) in enumerate(zip(materials, mesh.materials)):
            ns, connect = mat.node_tree.nodes, mat.node_tree.links.new
            target = ns.get("Material Output").inputs[0]
            if m["color"][3] == 0:
                connect(ns.new("ShaderNodeBsdfTransparent").outputs[0], target)
                continue
            em = ns.new("ShaderNodeEmission")
            connect(em.outputs[0], target)
            if mode == "normal":
                scale = ns.new("ShaderNodeVectorMath")
                scale.operation = "MULTIPLY_ADD"
                scale.inputs[1].default_value = (0.5,) * 3
                scale.inputs[2].default_value = (0.5,) * 3
                connect(
                    ns.new("ShaderNodeNewGeometry").outputs["True Normal"],
                    scale.inputs[0],
                )
                connect(scale.outputs[0], em.inputs[0])
            else:
                data = ns.new("ShaderNodeCombineXYZ")
                # 16-bit PNG: red=material slot + 1; green=depth (mm); blue=placement index.
                data.inputs[0].default_value = (idx + 1) / 65535
                source = ns.new("ShaderNodeAttribute")
                source.attribute_name = "form_placement"
                connect(source.outputs["Fac"], data.inputs[2])
                scale = ns.new("ShaderNodeMath")
                scale.operation = "MULTIPLY"
                scale.inputs[1].default_value = 1000 / 65535
                connect(
                    ns.new("ShaderNodeCameraData").outputs["View Z Depth"],
                    scale.inputs[0],
                )
                connect(scale.outputs[0], data.inputs[1])
                connect(data.outputs[0], em.inputs[0])
        scene.render.filepath = str(job / (mode + ".png"))
        bpy.ops.render.render(write_still=True)


if "--source-passes" in sys.argv:
    reference_passes()
else:
    if "--ink-only" not in sys.argv:
        print("FORM_STAGE light", flush=True)
        bpy.ops.render.render(write_still=True)
    actual = camera.matrix_world.copy()
    projection = camera.calc_matrix_camera(
        bpy.context.evaluated_depsgraph_get(), x=cam["width"], y=cam["height"]
    )
    calibration = dict(
        world=[list(row) for row in actual],
        projection=[list(row) for row in projection],
        lens_mm=data.lens,
        sensor_height_mm=data.sensor_height,
        exposure_ev=scene.view_settings.exposure,
        sun_power=sun.energy,
        sun_angle=sun.angle,
        sky_strength=bg.inputs[1].default_value,
    )
    (job / "report.json").write_text(
        json.dumps(
            dict(
                device=backend,
                triangles=n,
                materials=counts,
                interior_ceiling=interior,
                calibration=calibration,
                panels=sorted(panels),
                panel_optics=dict(
                    material_slots=[j + 1 for j in sorted(filtered_panels)],
                    model="schlick_plate_v1" if filtered_panels else None,
                    estimated_ior=PANEL_IOR_ESTIMATE if filtered_panels else None,
                    measured_distribution=False,
                ),
            ),
            indent=2,
        )
    )

    # A second, unlit pass protects legibility from denoising and tone mapping.
    def artwork(m):
        # Unknown textures may contain printed artwork or lettering.
        return bool(m["image"]) and (photo or classify(m["name"]) == "print")

    if "--reuse-masks" not in sys.argv and any(map(artwork, materials)):
        print("FORM_STAGE ink", flush=True)
        if photo:
            scene.cycles.filter_width = 1.15
            scene.view_settings.look = "None"
            scene.render.dither_intensity = 0
        for mat, m in zip(mesh.materials, materials):
            nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
            kind = classify(m["name"])
            if kind == "glass" or m["color"][3] < 0.4:
                if photo:
                    link(
                        nodes.new("ShaderNodeBsdfTransparent").outputs[0],
                        nodes.get("Material Output").inputs[0],
                    )
                continue
            if artwork(m):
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

    if photo and "--ink-only" not in sys.argv and "--reuse-masks" not in sys.argv:
        reference_passes()
