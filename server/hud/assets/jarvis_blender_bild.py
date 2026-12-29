import bpy, math
from mathutils import Vector
# Bild vom Modell ohne Grafikkarte (Cycles auf dem Prozessor). ZIEL und ANSICHTEN setzt Jarvis davor.
sz = bpy.context.scene
dep = bpy.context.evaluated_depsgraph_get()
teile = [o for o in sz.objects if o.type in {"MESH", "CURVE", "SURFACE", "META", "FONT"} and not o.hide_render]
if not teile:
    raise ValueError("Die Szene ist leer, es gibt kein sichtbares Objekt.")
pkt = [o.evaluated_get(dep).matrix_world @ Vector(c) for o in teile for c in o.evaluated_get(dep).bound_box]
lo = Vector((min(p.x for p in pkt), min(p.y for p in pkt), min(p.z for p in pkt)))
hi = Vector((max(p.x for p in pkt), max(p.y for p in pkt), max(p.z for p in pkt)))
mitte, r = (lo + hi) / 2, max((hi - lo).length / 2, 0.01)
alt_kamera, alt_welt, neu = sz.camera, sz.world, []
welt = bpy.data.worlds.new("jarvis_bild")
welt.use_nodes = True
for n in welt.node_tree.nodes:
    if n.type == "BACKGROUND":
        n.inputs[0].default_value = (0.75, 0.82, 0.9, 1)
        n.inputs[1].default_value = 0.7
sz.world = welt
sonne = bpy.data.objects.new("jarvis_sonne", bpy.data.lights.new("jarvis_sonne", "SUN"))
sonne.data.energy = 3.0
sonne.rotation_euler = (0.8, 0.15, 0.6)
kamera = bpy.data.objects.new("jarvis_kamera", bpy.data.cameras.new("jarvis_kamera"))
kamera.data.lens = 50
kamera.data.clip_end = r * 50
kamera.data.clip_start = r / 100
for o in (sonne, kamera):
    sz.collection.objects.link(o)
    neu.append(o)
sz.camera = kamera
sz.render.engine = "CYCLES"
sz.cycles.device = "CPU"
sz.cycles.samples = 24
sz.cycles.use_denoising = False
sz.render.resolution_x = sz.render.resolution_y = 512
sz.render.resolution_percentage = 100
sz.render.image_settings.file_format = "PNG"
try:
    for name, richtung in ANSICHTEN:  # noqa: F821
        v = Vector(richtung).normalized()
        kamera.location = mitte + v * r * 3.1
        kamera.rotation_euler = (-v).to_track_quat("-Z", "Y").to_euler()
        sz.render.filepath = ZIEL + name + ".png"  # noqa: F821
        bpy.ops.render.render(write_still=True)
finally:
    for o in neu:
        bpy.data.objects.remove(o)
    sz.camera, sz.world = alt_kamera, alt_welt
netze = [o.evaluated_get(dep) for o in sz.objects if o.type == "MESH"]
print("MASSE", round(hi.x - lo.x, 3), round(hi.y - lo.y, 3), round(hi.z - lo.z, 3), "OBJEKTE", len(teile), "FLAECHEN", sum(len(o.data.polygons) for o in netze))
