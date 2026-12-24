# Copyright (c) 2026 Nils Duval - MotionSpell
# Licensed under the License terms and conditions for use, reproduction,
# and distribution of 5GMAG software (the “License”).
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://www.5g-mag.com/license .
# Unless required by applicable law or agreed to in writing, software distributed under the License is
# distributed on an “AS IS” BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.

"""
Story rules converted to glTF interactivity, in three versions. Plain Python, no bpy.

A rule, as exported in the timeline's metadata["mpeg_story"]["rules"]:
    {"when": "tap", "target": <node name>}   or   {"when": <event name>}    the trigger
    "if": <state>                                                           optional condition
    "set": {<state>: true}                                                  optional state change
    "do": "play" | "show" | "hide", "object": <node name>                   optional action
Events are emitted by the story's emit cues, at media times.

    mpeg     MPEG_scene_interactivity (ISO/IEC 23090-14). No state and no custom events: conditions, state changes
             and event rules are dropped. Taps are TRIGGER_USER_INPUT on the node.
    khr      KHR_interactivity, with KHR_node_selectability and KHR_node_visibility. State is graph variables.
             There is no media clock: events are scheduled from the graph start, and media cannot be played.
    hybrid   The KHR graph, linked to the MPEG media by custom events: the player sends "media/cue/<name>" when
             the media reaches the cue, and receives "media/play" to play an MPEG_media item. These events
             are a 5G-MAG convention, described in the event's extras.

convert() edits the glTF document in place and returns one report line per rule.
"""

VARIANTS = ("mpeg", "khr", "hybrid")

MPEG_SI, MPEG_NI = "MPEG_scene_interactivity", "MPEG_node_interactivity"
KHR_I, KHR_SEL, KHR_VIS = "KHR_interactivity", "KHR_node_selectability", "KHR_node_visibility"

# ISO/IEC 23090-14 enumerations
TRIGGER_USER_INPUT = 2
ACTION_ACTIVATE, ACTION_ANIMATION, ACTION_MEDIA = 0, 3, 4
ENABLED, DISABLED = 0, 1
TRIGGER_ACTIVATE_EACH_ENTER = 1
SEQUENTIAL = 0
ANIMATION_PLAY, MEDIA_PLAY = 0, 0

# ISO/IEC 23090-14 8.2 (Table 33): userInputDescription follows the OpenXR input path description (OpenXR 1.0,
# section 6). A tap is the select click of the Khronos Simple Controller profile; binding it to a touch screen,
# a mouse or a controller is the player's job.
DEFAULT_INPUT = "/user/hand/right/input/select/click"
_OPENXR_INPUT = __import__("re").compile(r"^/user/[a-z0-9_-]+(/[a-z0-9_-]+)*/input/[a-z0-9_-]+(/[a-z0-9_-]+)?$")


def is_openxr_input(path):
    """True for an OpenXR input path: /user/<top-level path>/input/<identifier>[/<component>]."""
    return bool(_OPENXR_INPUT.match(path))


class RulesError(ValueError):
    pass


def describe(rule):
    parts = [f"tap {rule.get('target')}" if rule.get("when") == "tap" else f"on {rule.get('when')}"]
    if "if" in rule:
        parts.append(f"if {rule['if']}")
    parts += [f"set {s}" for s in rule.get("set", {})]
    if "do" in rule:
        parts.append(f"{rule['do']} {rule.get('object')}")
    return ", ".join(parts)


def _node(doc, name):
    found = [i for i, n in enumerate(doc.get("nodes", [])) if n.get("name") == name]
    if len(found) != 1:
        raise RulesError(f"'{name}': {len(found)} glTF nodes have this name, exactly one is needed")
    return found[0]


def _subtree(doc, root):
    out, todo = set(), [root]
    while todo:
        n = todo.pop()
        out.add(n)
        todo += doc["nodes"][n].get("children", [])
    return out


def _animation(doc, node):
    """Index of the first animation that animates the node or its children, or None."""
    nodes = _subtree(doc, node)
    for i, a in enumerate(doc.get("animations", [])):
        if any(c["target"].get("node") in nodes for c in a["channels"]):
            return i
    return None


def _animation_end(doc, index):
    a = doc["animations"][index]
    used = {c["sampler"] for c in a["channels"]}
    return max(doc["accessors"][a["samplers"][s]["input"]]["max"][0] for s in used)


def _media(doc, node):
    """MPEG_media index of the node's first audio source, or None."""
    sources = doc["nodes"][node].get("extensions", {}).get("MPEG_audio_spatial", {}).get("sources", [])
    for s in sources:
        for a in s.get("accessors", []):
            view = doc["bufferViews"][doc["accessors"][a]["bufferView"]]
            circular = doc["buffers"][view["buffer"]].get("extensions", {}).get("MPEG_buffer_circular")
            if circular is not None:
                return circular["media"]
    return None


def _play_target(doc, rule):
    """('animation', index) or ('media', index) for a play action."""
    node = _node(doc, rule["object"])
    anim = _animation(doc, node)
    if anim is not None:
        return "animation", anim
    media = _media(doc, node)
    if media is not None:
        return "media", media
    raise RulesError(f"play {rule['object']}: the object has no animation and no audio source")


def _use(doc, *names):
    used = doc.setdefault("extensionsUsed", [])
    used += [n for n in names if n not in used]


def _check(rule, index, events):
    when = rule.get("when")
    if when is None:
        raise RulesError(f"rule {index + 1}: no trigger")
    if when != "tap" and when not in events:
        raise RulesError(f"rule {index + 1}: no emit cue sends the event '{when}'")
    if "do" in rule and rule["do"] not in ("play", "show", "hide"):
        raise RulesError(f"rule {index + 1}: unknown action '{rule['do']}'")


# -- MPEG_scene_interactivity -----------------------------------------------------------------------------

def _mpeg(doc, scene, rules, events, input_path):
    ext = doc["scenes"][scene].setdefault("extensions", {}).setdefault(MPEG_SI, {})
    triggers, actions, behaviors = (ext.setdefault(k, []) for k in ("triggers", "actions", "behaviors"))
    report = []
    for i, rule in enumerate(rules):
        head = f"rule {i + 1} ({describe(rule)})"
        if "if" in rule:
            report.append(f"{head}: dropped, MPEG interactivity has no state to test '{rule['if']}'")
            continue
        if rule["when"] != "tap":
            report.append(f"{head}: dropped, MPEG interactivity has no custom events (an unconditional "
                          f"action at a media time is a cue)")
            continue
        if "do" not in rule:
            report.append(f"{head}: dropped, it only sets a state and MPEG interactivity has none")
            continue
        node = _node(doc, rule["target"])
        triggers.append({"type": TRIGGER_USER_INPUT, "nodes": [node], "userInputDescription": input_path})
        node_ext = doc["nodes"][node].setdefault("extensions", {}).setdefault(MPEG_NI, {})
        if not any(t["type"] == TRIGGER_USER_INPUT for t in node_ext.setdefault("triggers", [])):
            node_ext["triggers"].append({"type": TRIGGER_USER_INPUT, "userInputParameters": ["gesture=tap"]})
        if rule["do"] == "play":
            kind, index = _play_target(doc, rule)
            action = ({"type": ACTION_ANIMATION, "animation": index, "animationControl": ANIMATION_PLAY}
                      if kind == "animation" else {"type": ACTION_MEDIA, "media": index, "mediaControl": MEDIA_PLAY})
        else:
            action = {"type": ACTION_ACTIVATE, "nodes": [_node(doc, rule["object"])],
                      "activationStatus": ENABLED if rule["do"] == "show" else DISABLED}
        actions.append(action)
        t = len(triggers) - 1
        behaviors.append({"triggers": [t], "actions": [len(actions) - 1], "triggersCombinationControl": f"#{t}",
                          "triggersActivationControl": TRIGGER_ACTIVATE_EACH_ENTER, "actionsControl": SEQUENTIAL})
        lost = list(rule.get("set", {}))
        report.append(f"{head}: " + (f"approximated, the state change {', '.join(lost)} is lost" if lost else "kept")
                      + f" (input {input_path})")
    if behaviors:
        _use(doc, MPEG_SI, MPEG_NI)
    else:
        del doc["scenes"][scene]["extensions"][MPEG_SI]
        if not doc["scenes"][scene]["extensions"]:
            del doc["scenes"][scene]["extensions"]
    return report


# -- KHR_interactivity -------------------------------------------------------------------------------------

class Graph:
    """A KHR_interactivity graph, built in an order that keeps value sources before and flow targets after."""

    def __init__(self):
        self.types, self.variables, self.events, self.declarations, self.nodes = [], [], [], [], []

    def type(self, signature):
        if signature not in [t["signature"] for t in self.types]:
            self.types.append({"signature": signature})
        return [t["signature"] for t in self.types].index(signature)

    def declaration(self, op, extension=None, outputs=None):
        d = {"op": op}
        if extension:
            d["extension"] = extension
            d["outputValueSockets"] = {k: {"type": self.type(v)} for k, v in (outputs or {}).items()}
        if d not in self.declarations:
            self.declarations.append(d)
        return self.declarations.index(d)

    def node(self, op, values=None, configuration=None, extension=None, outputs=None):
        n = {"declaration": self.declaration(op, extension, outputs)}
        if configuration:
            n["configuration"] = {k: {"value": v if isinstance(v, list) else [v]} for k, v in configuration.items()}
        if values:
            n["values"] = values
        self.nodes.append(n)
        return len(self.nodes) - 1

    def value(self, signature, value):
        return {"type": self.type(signature), "value": value if isinstance(value, list) else [value]}

    def flow(self, src, dst, socket="out"):
        assert dst > src, "flows go forward"
        self.nodes[src].setdefault("flows", {})[socket] = {"node": dst}

    def to_json(self):
        g = {}
        for k in ("types", "variables", "events", "declarations", "nodes"):
            if getattr(self, k):
                g[k] = getattr(self, k)
        return {"graphs": [g], "graph": 0}


SELECT_OUTPUTS = {"selectedNode": "ref", "controllerIndex": "int", "selectionPoint": "float3",
                  "selectionRayOrigin": "float3", "event": "ref"}


def _khr(doc, scene, rules, events, hybrid):
    g, report = Graph(), []
    states = sorted({s for r in rules for s in list(r.get("set", {})) + ([r["if"]] if "if" in r else [])})
    var = {}
    for s in states:
        var[s] = len(g.variables)
        g.variables.append({"type": g.type("bool"), "value": [False], "name": s})

    media = doc["scenes"][scene].get("extensions", {}).get("MPEG_scene_dynamic", {}).get("media")
    event_index, media_play = {}, None
    used_events = sorted({r["when"] for r in rules if r["when"] != "tap"})
    for name in used_events:
        event_index[name] = len(g.events)
        if hybrid:
            convention = {"times": events[name]}
            if media is not None:
                convention["media"] = media
            g.events.append({"id": f"media/cue/{name}", "name": name, "extras": {"mpeg_story": convention}})
        else:
            g.events.append({"name": name})
    if not hybrid:
        # no media clock: each emit is scheduled from the graph start
        for name in used_events:
            for t in events[name]:
                start = g.node("event/onStart")
                delay = g.node("flow/setDelay", values={"duration": g.value("float", float(t))})
                send = g.node("event/send", configuration={"event": event_index[name]})
                g.flow(start, delay)
                g.flow(delay, send, "done")

    for i, rule in enumerate(rules):
        head = f"rule {i + 1} ({describe(rule)})"
        notes = []
        if rule["when"] == "tap":
            node = _node(doc, rule["target"])
            doc["nodes"][node].setdefault("extensions", {}).setdefault(KHR_SEL, {"selectable": True})
            entry = g.node("event/onSelect", configuration={"nodeIndex": node}, extension=KHR_SEL,
                           outputs=SELECT_OUTPUTS)
        else:
            entry = g.node("event/receive", configuration={"event": event_index[rule["when"]]})
            if not hybrid:
                notes.append("the event is timed from the graph start, not the media: pause, seek and loop "
                             "are not followed")
        last, socket = entry, "out"
        if "if" in rule:
            get = g.node("variable/get", configuration={"variable": var[rule["if"]]})
            branch = g.node("flow/branch", values={"condition": {"node": get, "socket": "value"}})
            g.flow(last, branch, socket)
            last, socket = branch, "true"
        if rule.get("set"):
            idx = [var[s] for s in rule["set"]]
            setter = g.node("variable/set", configuration={"variables": idx},
                            values={str(v): g.value("bool", True) for v in idx})
            g.flow(last, setter, socket)
            last, socket = setter, "out"
        if "do" in rule:
            action = None
            if rule["do"] in ("show", "hide"):
                target = _node(doc, rule["object"])
                action = g.node("pointer/set",
                                configuration={"pointer": f"/nodes/{target}/extensions/{KHR_VIS}/visible",
                                               "type": g.type("bool")},
                                values={"value": g.value("bool", rule["do"] == "show")})
                _use(doc, KHR_VIS)
            else:
                kind, index = _play_target(doc, rule)
                if kind == "animation":
                    action = g.node("animation/start", values={
                        "animation": g.value("ref", f"/animations/{index}"),
                        "startTime": g.value("float", 0.0),
                        "endTime": g.value("float", float(_animation_end(doc, index))),
                        "speed": g.value("float", 1.0)})
                elif hybrid:
                    if media_play is None:
                        media_play = len(g.events)
                        g.events.append({"id": "media/play", "name": "play media",
                                         "values": {"media": {"type": g.type("int"), "value": [-1]}}})
                    action = g.node("event/send", configuration={"event": media_play},
                                    values={"media": g.value("int", index)})
                else:
                    notes.append("dropped: KHR interactivity cannot play media")
            if action is not None:
                g.flow(last, action, socket)
        dropped = [n for n in notes if n.startswith("dropped")]
        if dropped and "set" not in rule:
            report.append(f"{head}: {dropped[0]}")
        elif notes:
            report.append(f"{head}: approximated, " + "; ".join(n.replace("dropped: ", "the action is dropped, ")
                                                              for n in notes))
        else:
            report.append(f"{head}: kept")
    if hybrid and used_events and media is None:
        report.append("note: the media events name no MPEG_media item, bind the media before building")
    doc.setdefault("extensions", {})[KHR_I] = g.to_json()
    _use(doc, KHR_I)
    if any(KHR_SEL in n.get("extensions", {}) for n in doc["nodes"]):
        _use(doc, KHR_SEL)
    return report


def convert(doc, rules, events, variant, scene=0, input_path=DEFAULT_INPUT):
    """Add the rules to `doc` as `variant`. `events` maps event names to their media times (emit cues)."""
    if variant not in VARIANTS:
        raise RulesError(f"unknown rules version '{variant}' (expected {', '.join(VARIANTS)})")
    for i, rule in enumerate(rules):
        _check(rule, i, events)
    if variant == "mpeg" and not is_openxr_input(input_path):
        raise RulesError(f"'{input_path}' is not an OpenXR input path (/user/<path>/input/<identifier>[/<component>]), "
                         f"as ISO/IEC 23090-14 requires for userInputDescription")
    if not rules:
        return []
    if variant == "mpeg":
        return _mpeg(doc, scene, rules, events, input_path)
    return _khr(doc, scene, rules, events, hybrid=variant == "hybrid")
