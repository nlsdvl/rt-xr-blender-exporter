#!/usr/bin/env python3
"""Placeholder scene and story: severed_line.gltf/.bin and severed_line.otio."""
import json, math, struct
import opentimelineio as otio
from opentimelineio.opentime import RationalTime as RT, TimeRange as TR
FPS, LEN = 24, 60
blob, views, acc = bytearray(), [], []
def add(rows, typ, comp=5126, fmt="f", bounds=False):
    o = len(blob); [blob.extend(struct.pack(f"<{len(r)}{fmt}", *r)) for r in rows]
    views.append({"buffer": 0, "byteOffset": o, "byteLength": len(blob) - o}); blob.extend(b"\0" * (-len(blob) % 4))
    a = {"bufferView": len(views) - 1, "componentType": comp, "count": len(rows), "type": typ}
    if bounds: a["min"], a["max"] = [min(c) for c in zip(*rows)], [max(c) for c in zip(*rows)]
    acc.append(a); return len(acc) - 1
pos = add([(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], "VEC3", bounds=True)
idx = add([(i,) for i in (0,1,3,0,3,2,4,6,7,4,7,5,0,4,5,0,5,1,2,3,7,2,7,6,0,2,6,0,6,4,1,5,7,1,7,3)], "SCALAR", 5123, "H")
colors = {"Gun_Solid": (.5,.5,.45), "Gun_Xray": (.3,.7,1), "Cable_1": (1,.6,0), "Cable_2": (1,.6,0),
          "Cable_3": (1,.6,0), "Message": (1,1,.4), "Cut_Mark": (.9,.1,.1), "CommandPost": (.6,.6,.6)}
place = {"Gun_Solid": (0,1,-3,2), "Gun_Xray": (0,1,-3,2), "Cable_1": (2,.1,-4,.3), "Cable_2": (3,.1,-5,.3),
         "Cable_3": (4,.1,-6,.3), "Message": (3,.6,-5,.2), "Cut_Mark": (3,.4,-5,.4), "CommandPost": (5,1,-7,2)}
mats = [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": [*c, 1]}} for n, c in colors.items()]
meshes = [{"name": n, "primitives": [{"attributes": {"POSITION": pos}, "indices": idx, "material": i}]} for i, n in enumerate(colors)]
nodes = [{"name": n, "mesh": i, "translation": list(place[n][:3]), "scale": [place[n][3]] * 3} for i, n in enumerate(colors)]
nodes.append({"name": "GuideCam", "camera": 0, "translation": [0, 1.7, 0]})
yaw = lambda d: (0, math.sin(math.radians(d) / 2), 0, math.cos(math.radians(d) / 2))
ti = add([(t,) for t in (0, 5, 20, 40, 60)], "SCALAR", bounds=True); ro = add([yaw(d) for d in (0, 0, -36, -31, 0)], "VEC4")
mt = add([(0,), (8,)], "SCALAR", bounds=True); mp = add([(2, .6, -4), (4, .6, -6)], "VEC3")  # the message runs along the line
doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes,
       "cameras": [{"type": "perspective", "perspective": {"yfov": 1, "znear": .1}}], "materials": mats, "meshes": meshes,
       "animations": [{"name": "guide", "samplers": [{"input": ti, "output": ro}], "channels": [{"sampler": 0, "target": {"node": 8, "path": "rotation"}}]},
                      {"name": "message", "samplers": [{"input": mt, "output": mp}], "channels": [{"sampler": 0, "target": {"node": 5, "path": "translation"}}]}],
       "accessors": acc, "bufferViews": views, "buffers": [{"uri": "severed_line.bin", "byteLength": len(blob)}]}
open("severed_line.bin", "wb").write(blob); json.dump(doc, open("severed_line.gltf", "w"), indent=1)
lanes = {"Guide": [("Guided look", 0, 60, {"do": "viewport", "target": "GuideCam"})],
  "Gun": [("Gun solid", 0, 8, {"do": "show", "target": "Gun_Solid"}), ("Gun transparent", 8, 60, {"do": "show", "target": "Gun_Xray"})],
  "Cable 1": [("Cable 1", 14, 60, {"do": "show", "target": "Cable_1"})],
  "Cable 2": [("Cable 2", 18, 36, {"do": "show", "target": "Cable_2"})],
  "Cable 3": [("Cable 3", 22, 60, {"do": "show", "target": "Cable_3"})],
  "Message": [("Message", 28, 36, {"do": "show", "target": "Message"})],
  "Events": [("Line cut", 36, 36.5, {"do": "emit", "event": "line_cut"})],
  "Cut": [("Cut mark", 36, 60, {"do": "show", "target": "Cut_Mark"})]}
tl = otio.schema.Timeline("The Severed Line"); f = lambda s: RT(round(s * FPS), FPS)
for name, clips in lanes.items():
    tr, at = otio.schema.Track(name, kind="Story"), 0
    for n, a, b, m in clips:
        if a > at: tr.append(otio.schema.Gap(source_range=TR(f(0), f(a - at))))
        tr.append(otio.schema.Clip(n, source_range=TR(f(0), f(b - a)), metadata={"mpeg_story": m})); at = b
    tl.tracks.append(tr)
tl.metadata["mpeg_story"] = {"rules": [
  {"when": "tap", "target": "Cable_1", "set": {"cable1": True}}, {"when": "tap", "target": "Cable_2", "if": "cable1", "set": {"cable2": True}},
  {"when": "line_cut", "if": "cable2", "do": "play", "object": "Message"}]}
otio.adapters.write_to_file(tl, "severed_line.otio")
