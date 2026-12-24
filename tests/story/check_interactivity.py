"""
Structural checks of the interactivity written by story/rules.py. Plain Python.

These follow the rules of the specifications for the subset of operations that rules.py writes. They are not a
validator: KHR_interactivity has no validator in this repository's tool chain, and the 5G-MAG player does not
run KHR_interactivity.

    khr_problems(gltf)   KHR_interactivity (2026 specification: types, variables, events, declarations, nodes)
    mpeg_problems(gltf)  MPEG_scene_interactivity and MPEG_node_interactivity (ISO/IEC 23090-14)
Each returns a list of problems, empty when the document passes.
"""

SELECT = {"selectedNode": "ref", "controllerIndex": "int", "selectionPoint": "float3",
          "selectionRayOrigin": "float3", "event": "ref"}

# op: (input flows, output flows, output value sockets, required configuration)
OPS = {
    "event/onStart": ((), ("out",), {"event": "ref"}, ()),
    "event/receive": ((), ("out",), {"event": "ref"}, ("event",)),
    "event/send": (("in",), ("out",), {}, ("event",)),
    "event/onSelect": ((), ("out",), SELECT, ("nodeIndex",)),
    "flow/setDelay": (("in", "cancel"), ("out", "err", "done"), {"lastDelay": "ref"}, ()),
    "flow/branch": (("in",), ("true", "false"), {}, ()),
    "variable/get": ((), (), {"value": None}, ("variable",)),
    "variable/set": (("in",), ("out",), {}, ("variables",)),
    "pointer/set": (("in",), ("out", "err"), {}, ("pointer", "type")),
    "animation/start": (("in",), ("out", "err", "done"), {}, ()),
}
EXTENSION_OPS = {"event/onSelect": "KHR_node_selectability"}
INPUTS = {"flow/setDelay": {"duration": "float"}, "flow/branch": {"condition": "bool"},
          "animation/start": {"animation": "ref", "startTime": "float", "endTime": "float", "speed": "float"}}
LENGTH = {"bool": 1, "int": 1, "float": 1, "ref": 1, "float2": 2, "float3": 3, "float4": 4}


def khr_problems(gltf):
    p = []
    ext = gltf.get("extensions", {}).get("KHR_interactivity")
    if ext is None:
        return ["no KHR_interactivity"]
    if "KHR_interactivity" not in gltf.get("extensionsUsed", []):
        p.append("KHR_interactivity not in extensionsUsed")
    graphs = ext.get("graphs", [])
    if not graphs or not 0 <= ext.get("graph", 0) < len(graphs):
        return p + ["no valid default graph"]
    g = graphs[ext.get("graph", 0)]
    types = [t["signature"] for t in g.get("types", [])]
    if len(set(types)) != len(types):
        p.append(f"duplicate type signatures {types}")
    sig = lambda i: types[i] if isinstance(i, int) and 0 <= i < len(types) else None

    def value_ok(where, v):
        t = sig(v.get("type"))
        if t is None:
            p.append(f"{where}: invalid type {v.get('type')}")
        elif "value" in v and len(v["value"]) != LENGTH.get(t, len(v["value"])):
            p.append(f"{where}: {t} value of length {len(v['value'])}")
        return t

    variables = g.get("variables", [])
    for i, v in enumerate(variables):
        value_ok(f"variable {i}", v)
    events = g.get("events", [])
    ids = [e["id"] for e in events if "id" in e]
    if len(set(ids)) != len(ids):
        p.append("duplicate event ids")
    for i, e in enumerate(events):
        if "event" in e.get("values", {}):
            p.append(f"event {i}: value socket named 'event'")
        for k, v in e.get("values", {}).items():
            value_ok(f"event {i}.{k}", v)

    decls = g.get("declarations", [])
    for i, d in enumerate(decls):
        if decls.index(d) != i:
            p.append(f"declaration {i} duplicates declaration {decls.index(d)}")
        op = d.get("op")
        if op not in OPS:
            p.append(f"declaration {i}: op {op} is not checked here")
        elif op in EXTENSION_OPS:
            outs = {k: sig(v.get("type")) for k, v in d.get("outputValueSockets", {}).items()}
            if d.get("extension") != EXTENSION_OPS[op] or outs != SELECT:
                p.append(f"declaration {i}: {op} needs extension {EXTENSION_OPS[op]} and its output sockets")
        elif "extension" in d or "inputValueSockets" in d or "outputValueSockets" in d:
            p.append(f"declaration {i}: core op {op} with extension properties")

    nodes = g.get("nodes", [])
    outputs = []  # value output sockets of each node: {id: type}
    for i, n in enumerate(nodes):
        where = f"node {i}"
        d = n.get("declaration")
        if not isinstance(d, int) or not 0 <= d < len(decls) or decls[d].get("op") not in OPS:
            p.append(f"{where}: invalid declaration {d}")
            outputs.append({})
            continue
        op = decls[d]["op"]
        in_flows, out_flows, outs, config = OPS[op]
        cfg = {k: v.get("value") for k, v in n.get("configuration", {}).items()}
        for k in config:
            if k not in cfg:
                p.append(f"{where} ({op}): no '{k}' configuration")
        expected = dict(INPUTS.get(op, {}))
        outs = dict(outs)
        if op == "variable/get" and cfg.get("variable"):
            v = cfg["variable"][0]
            outs["value"] = sig(variables[v]["type"]) if 0 <= v < len(variables) else None
            if outs["value"] is None:
                p.append(f"{where}: invalid variable {v}")
        if op == "variable/set" and cfg.get("variables"):
            for v in cfg["variables"]:
                if not 0 <= v < len(variables):
                    p.append(f"{where}: invalid variable {v}")
                else:
                    expected[str(v)] = sig(variables[v]["type"])
        if op in ("event/send", "event/receive") and cfg.get("event"):
            e = cfg["event"][0]
            if not 0 <= e < len(events):
                p.append(f"{where}: invalid event {e}")
            else:
                sockets = {k: sig(v["type"]) for k, v in events[e].get("values", {}).items()}
                (expected if op == "event/send" else outs).update(sockets)
        if op == "event/onSelect" and cfg.get("nodeIndex"):
            if not 0 <= cfg["nodeIndex"][0] < len(gltf.get("nodes", [])):
                p.append(f"{where}: invalid nodeIndex {cfg['nodeIndex'][0]}")
        if op == "pointer/set" and cfg.get("pointer"):
            pointer = cfg["pointer"][0]
            if "{" in pointer or "[" in pointer:
                p.append(f"{where}: template pointers are not checked here")
            expected["value"] = sig(cfg.get("type", [None])[0])
            parts = pointer.split("/")
            if parts[1] == "nodes" and not 0 <= int(parts[2]) < len(gltf.get("nodes", [])):
                p.append(f"{where}: pointer {pointer} names no node")
            if pointer.endswith("/extensions/KHR_node_visibility/visible") and \
                    "KHR_node_visibility" not in gltf.get("extensionsUsed", []):
                p.append(f"{where}: KHR_node_visibility not in extensionsUsed")
        values = n.get("values", {})
        if set(values) != set(expected):
            p.append(f"{where} ({op}): input values {sorted(values)}, expected {sorted(expected)}")
        for k, v in values.items():
            if "node" in v:
                src = v["node"]
                if not isinstance(src, int) or not 0 <= src < i:
                    p.append(f"{where}.{k}: value source {src} is not an earlier node")
                    continue
                socket = v.get("socket", "value")
                t = outputs[src].get(socket, "missing")
                if t == "missing":
                    p.append(f"{where}.{k}: node {src} has no output '{socket}'")
                elif expected.get(k) and t != expected[k]:
                    p.append(f"{where}.{k}: {t} given, {expected[k]} expected")
            else:
                t = value_ok(f"{where}.{k}", v)
                if expected.get(k) and t != expected[k]:
                    p.append(f"{where}.{k}: {t} given, {expected[k]} expected")
                if t == "ref" and "value" in v and not str(v["value"][0]).startswith("/"):
                    p.append(f"{where}.{k}: ref value is not a JSON pointer")
        for k, f in n.get("flows", {}).items():
            if k not in out_flows:
                p.append(f"{where} ({op}): no output flow '{k}'")
            dst = f.get("node")
            if not isinstance(dst, int) or not i < dst < len(nodes):
                p.append(f"{where}.{k}: flow target {dst} is not a later node")
                continue
            dst_decl = nodes[dst].get("declaration")
            dst_op = decls[dst_decl]["op"] if isinstance(dst_decl, int) and 0 <= dst_decl < len(decls) else None
            if dst_op in OPS and f.get("socket", "in") not in OPS[dst_op][0]:
                p.append(f"{where}.{k}: node {dst} ({dst_op}) has no input flow '{f.get('socket', 'in')}'")
        outputs.append(outs)

    if any(decls[n["declaration"]]["op"] == "event/onSelect" for n in nodes) and \
            "KHR_node_selectability" not in gltf.get("extensionsUsed", []):
        p.append("KHR_node_selectability not in extensionsUsed")
    return p


# -- MPEG -------------------------------------------------------------------------------------------------

def mpeg_problems(gltf, scene=0):
    p = []
    ext = gltf["scenes"][scene].get("extensions", {}).get("MPEG_scene_interactivity")
    if ext is None:
        return ["no MPEG_scene_interactivity"]
    for name in ("MPEG_scene_interactivity", "MPEG_node_interactivity"):
        if name not in gltf.get("extensionsUsed", []):
            p.append(f"{name} not in extensionsUsed")
    nodes, n_nodes = gltf.get("nodes", []), len(gltf.get("nodes", []))
    triggers, actions = ext.get("triggers", []), ext.get("actions", [])
    for i, t in enumerate(triggers):
        if t.get("type") not in (0, 1, 2, 3):
            p.append(f"trigger {i}: type {t.get('type')}")
        for n in t.get("nodes", []):
            if not 0 <= n < n_nodes:
                p.append(f"trigger {i}: invalid node {n}")
        if t.get("type") == 2:
            path = t.get("userInputDescription", "")
            if not __import__("re").match(r"^/user/[a-z0-9_-]+(/[a-z0-9_-]+)*/input/[a-z0-9_-]+(/[a-z0-9_-]+)?$", path):
                p.append(f"trigger {i}: userInputDescription '{path}' is not an OpenXR input path")
            for n in t.get("nodes", []):
                node_triggers = nodes[n].get("extensions", {}).get("MPEG_node_interactivity", {}).get("triggers", [])
                if not any(nt.get("type") == 2 and nt.get("userInputParameters") for nt in node_triggers):
                    p.append(f"trigger {i}: node {n} has no user input trigger with userInputParameters")
    for i, a in enumerate(actions):
        kind = a.get("type")
        if kind == 0:
            if a.get("activationStatus") not in (0, 1) or not a.get("nodes"):
                p.append(f"action {i}: ACTION_ACTIVATE needs nodes and an activationStatus")
            for n in a.get("nodes", []):
                if not 0 <= n < n_nodes:
                    p.append(f"action {i}: invalid node {n}")
        elif kind == 3:
            if not 0 <= a.get("animation", -1) < len(gltf.get("animations", [])):
                p.append(f"action {i}: invalid animation {a.get('animation')}")
        elif kind == 4:
            media = gltf.get("extensions", {}).get("MPEG_media", {}).get("media", [])
            if not 0 <= a.get("media", -1) < len(media):
                p.append(f"action {i}: invalid media {a.get('media')}")
        else:
            p.append(f"action {i}: type {kind} is not checked here")
    for i, b in enumerate(ext.get("behaviors", [])):
        for t in b.get("triggers", []):
            if not 0 <= t < len(triggers):
                p.append(f"behavior {i}: invalid trigger {t}")
        for a in b.get("actions", []):
            if not 0 <= a < len(actions):
                p.append(f"behavior {i}: invalid action {a}")
        combination = b.get("triggersCombinationControl", "")
        named = {int(x) for x in __import__("re").findall(r"#(\d+)", combination)}
        if named != set(b.get("triggers", [])):
            p.append(f"behavior {i}: triggersCombinationControl '{combination}' does not name its triggers")
        if b.get("triggersActivationControl") not in range(6) or b.get("actionsControl") not in (0, 1):
            p.append(f"behavior {i}: invalid activation or actions control")
    return p
