"""Headless NPR look benchmark. Run: Blender -b --factory-startup -P npr_bench.py -- <variant> <outdir>"""
import bpy, sys, time, math, os

variant, outdir = sys.argv[sys.argv.index("--") + 1:][:2]
os.makedirs(outdir, exist_ok=True)

# clean scene
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.render.resolution_x, sc.render.resolution_y = 1080, 1920
sc.eevee.taa_render_samples = 16
sc.render.image_settings.file_format = "PNG"
sc.frame_start, sc.frame_end = 1, 6

def toon_mat(name, color):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if variant == "principled":
        b = nt.nodes.new("ShaderNodeBsdfPrincipled")
        b.inputs["Base Color"].default_value = color
        nt.links.new(b.outputs[0], out.inputs[0]); return m
    d = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0.0, [c * 0.45 for c in color[:3]] + [1]
    e[1].position, e[1].color = 0.35, color
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(d.outputs[0], s2r.inputs[0])
    nt.links.new(s2r.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m

def ink_mat():
    m = bpy.data.materials.new("ink"); m.use_nodes = True
    m.use_backface_culling = True
    m.use_backface_culling_shadow = True
    nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[0].default_value = (0.02, 0.015, 0.01, 1)
    nt.links.new(em.outputs[0], out.inputs[0]); return m

# simple "character": body capsule, head, two eyes, 3 copies to load the scene
chars = bpy.data.collections.new("chars"); sc.collection.children.link(chars)
skin = toon_mat("skin", (0.85, 0.6, 0.45, 1)); cloth = toon_mat("cloth", (0.7, 0.2, 0.15, 1))
objs = []
for i, x in enumerate((-1.6, 0, 1.6)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.55, location=(x, 0, 2.3), segments=48, ring_count=24)
    h = bpy.context.object; h.data.materials.append(skin)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.45, depth=1.4, location=(x, 0, 1.0), vertices=48)
    b = bpy.context.object; b.data.materials.append(cloth)
    for o in (h, b):
        o.data.shade_smooth()
        for c in o.users_collection: c.objects.unlink(o)
        chars.objects.link(o); objs.append(o)
bpy.ops.mesh.primitive_plane_add(size=20); g = bpy.context.object
g.data.materials.append(toon_mat("ground", (0.35, 0.25, 0.18, 1)))

bpy.ops.object.light_add(type="SUN", location=(3, -4, 6)); sun = bpy.context.object
sun.rotation_euler = (math.radians(50), 0, math.radians(35)); sun.data.energy = 3
bpy.ops.object.camera_add(location=(0, -9, 2.0), rotation=(math.radians(88), 0, 0))
cam = bpy.context.object; sc.camera = cam; cam.data.lens = 35
# animate camera a little so frames differ
cam.keyframe_insert("location", frame=1); cam.location.x = 0.6; cam.keyframe_insert("location", frame=6)

if variant in ("hull", "all"):
    ink = ink_mat()
    for o in objs:
        o.data.materials.append(ink)
        mod = o.modifiers.new("outline", "SOLIDIFY")
        mod.thickness = 0.03; mod.offset = 1.0; mod.use_flip_normals = True; mod.use_rim = False
        mod.material_offset = len(o.data.materials) - 1
if variant in ("lineart", "all"):
    bpy.ops.object.grease_pencil_add(type="LINEART_COLLECTION")
    gp = bpy.context.object
    for m in gp.modifiers:
        if m.type == "LINEART":
            m.source_collection = chars
            for attr in ("radius", "thickness"):
                if hasattr(m, attr):
                    setattr(m, attr, 0.01 if attr == "radius" else 6); break
if variant == "freestyle":
    sc.render.use_freestyle = True
    sc.render.line_thickness = 2.0
    fs = bpy.context.view_layer.freestyle_settings
    ls = fs.linesets.new("ink") if len(fs.linesets) == 0 else fs.linesets[0]
    if ls.linestyle is None:
        ls.linestyle = bpy.data.linestyles.new("ink")
    ls.linestyle.color = (0.02, 0.015, 0.01)
if variant in ("kuwahara",):
    ng = bpy.data.node_groups.new("comp", "CompositorNodeTree")
    sc.compositing_node_group = ng
    rl = ng.nodes.new("CompositorNodeRLayers")
    kw = ng.nodes.new("CompositorNodeKuwahara")
    try:
        kw.variation = "ANISOTROPIC"
    except Exception:
        pass
    go = ng.nodes.new("NodeGroupOutput")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    ng.links.new(rl.outputs["Image"], kw.inputs[0])
    ng.links.new(kw.outputs[0], go.inputs[0])

times = []
for f in range(1, 7):
    sc.frame_set(f)
    sc.render.filepath = os.path.join(outdir, f"{variant}_{f:02d}.png")
    t = time.perf_counter(); bpy.ops.render.render(write_still=True); times.append(time.perf_counter() - t)
print("BENCH", variant, "first=%.2f" % times[0], "steady_median=%.2f" % sorted(times[1:])[len(times[1:]) // 2],
      "all=" + ",".join("%.2f" % t for t in times))
