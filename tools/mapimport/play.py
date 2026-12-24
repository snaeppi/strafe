"""What a Source map does to its player: what is solid, what teleports or pushes, where the timer runs.

The zones come from the description Momentum Mod keeps next to a map, the rest from the map's entities.
"""

import dataclasses
import re

import numpy as np

import bsp as source
import model
import solid
import vmt

# func_bhop does not say how long a player may stand on it. A quarter of a second is what the hop
# blocks of our own maps allow.
BLOCK_SECONDS = 0.25
START_SPEED = 350  # ground speed that Momentum's start zones allow if they limit it
PORTAL_DEPTH = 128  # the opening cut into the wall behind a portal
HULL_HALF = 16

NOT_SOLID = {"func_illusionary", "func_dustmotes", "func_dustcloud", "func_smokevolume", "func_precipitation"}
SOLID_CLASSES = {"func_wall", "func_wall_toggle", "func_brush", "func_breakable", "func_bhop", "func_button", "func_door",
                 "func_detail", "func_lod", "func_physbox", "func_rotating", "func_tracktrain", "func_movelinear",
                 "momentary_rot_button", "func_tanktrain", "func_plat"}


@dataclasses.dataclass
class Volume:
    kind: str
    planes: tuple  # normals, distances
    stage: int = 0
    param: tuple = (0, 0, 0)
    target: int = 0


@dataclasses.dataclass
class Teleport:
    origin: tuple
    yaw: float
    velocity: str = "keep"
    turns_view: bool = False
    from_: tuple = (0, 0, 0)


@dataclasses.dataclass
class Portal:
    origin: np.ndarray
    yaw: float
    half_width: float
    half_height: float
    name: str
    leads_to: np.ndarray


@dataclasses.dataclass
class Play:
    solids: list
    volumes: list
    teleports: list
    spawns: list       # (origin, yaw) per stage
    stage_names: list  # name and "stage" or "checkpoint"
    portals: list
    max_velocity: float
    notes: list        # what the original does and this map does not


def vector(text, default=(0.0, 0.0, 0.0)):
    parts = re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", text or "")
    return np.array([float(p) for p in parts[:3]]) if len(parts) >= 3 else np.array(default, float)


def number(entity, key, default=0.0):
    return vmt.number(entity.get(key), default)


def surface_kinds(game_map, files):
    """For a texinfo the name of the sound its surface makes: stone, metal, glass or wood."""
    names = {}
    for i, name in enumerate(game_map.names):
        found = vmt.load(files, name)
        prop = (found[1].get("$surfaceprop") or "") if found else ""
        names[i] = surface_kind(prop if isinstance(prop, str) else "", name)

    def of(texinfo):
        return names.get(int(game_map.texinfo[texinfo]["texdata"]), "stone") if 0 <= texinfo < len(game_map.texinfo) else "stone"
    return of


def surface_kind(prop, name):
    text = f"{prop} {name}".lower()
    for kind, words in (("metal", ("metal", "grate", "chain", "vent", "steel")), ("glass", ("glass", "ice", "crystal", "neon")),
                        ("wood", ("wood", "plank", "crate"))):
        if any(re.search(rf"(^|[ _/]){w}", text) for w in words):
            return kind
    return "stone"


class Reader:
    def __init__(self, game_map, files, zones):
        self.map, self.files, self.zones = game_map, files, zones
        self.surf = zones["name"].startswith("surf")
        self.entities = game_map.entities()
        self.surface_of = surface_kinds(game_map, files)
        self.solids, self.volumes, self.teleports, self.notes, self.portals = [], [], [], [], []
        self.destinations = {}
        for e in self.entities:
            if e.get("classname") in ("info_teleport_destination", "info_target") and e.get("targetname"):
                self.destinations.setdefault(e["targetname"].lower(),
                                             (vector(e.get("origin")), float(vector(e.get("angles"))[1])))
        # A name that a player starts without. Filters on names let only those pass who got one.
        self.filters = {e.get("targetname", "").lower(): e for e in self.entities if e.get("classname", "").startswith("filter")}

    def read(self):
        self._world()
        self._displacements()
        self._props()
        for e in self.entities:
            self._entity(e)
        self._make_portals()
        spawns, names = self._timer()
        settings = self.zones["zones"]
        # Zero means no limit. What is not stated is 3500 on surf maps and no limit on bhop maps.
        limit = float(settings.get("maxVelocity") or (3500 if self.surf and "maxVelocity" not in settings else 1e6))
        return Play(self.solids, self.volumes, self.teleports, spawns, names, self.portals, limit, self.notes)

    # ---- Solid things ----

    def _world(self):
        self.solids += solid.model_solids(self.map, 0, (0, 0, 0), self.surface_of)

    def _displacements(self):
        for i, (_, _, flags, _, contents, face) in enumerate(self.map.dispinfo):
            no_hull = flags & 0x80000000 and flags & 4
            if no_hull or not contents & source.PLAYER_SOLID:
                continue
            grid = solid.displacement_grid(self.map, i)
            if grid is None:
                continue
            name = self.map.names[self.map.texinfo[self.map.faces[face]["texinfo"]]["texdata"]]
            if name.endswith("_skybox"):
                continue  # a miniature far away that is drawn large
            self.solids += solid.displacement_solids(grid[0], self.surface_of(int(self.map.faces[face]["texinfo"])))

    def _props(self):
        models = {}
        for prop in model.static_props(self.map):
            if prop.solid == 0:
                continue
            if prop.name not in models:
                try:
                    models[prop.name] = model.Model(self.files, prop.name).solids(surface_kind("", prop.name))
                except model.BadModel as e:
                    models[prop.name] = []
                    self.notes.append(f"{prop.name} is solid in the original, but {e}")
            self.solids += [model.placed_solid(s, prop.matrix, prop.origin) for s in models[prop.name]]

    def _brushes(self, entity, contents=0):
        name = entity.get("model", "")
        if not name.startswith("*"):
            return []
        return solid.model_solids(self.map, int(name[1:]), vector(entity.get("origin")), self.surface_of, contents)

    # ---- Entities ----

    def _entity(self, e):
        kind = e.get("classname") or ""
        if number(e, "startdisabled") and kind.startswith("trigger"):
            self.notes.append(f"a {kind} that is off at the start stays off")
        elif kind == "trigger_teleport":
            self._teleport(e)
        elif kind == "func_bhop":
            self._block(e)
        elif kind == "trigger_push":
            self._push(e)
        elif kind == "trigger_hurt":
            if self._lets_pass(e) and number(e, "damage") >= 100:
                self._volumes("reset", e)
        elif kind == "trigger_multiple":
            self._multiple(e)
        elif kind == "trigger_gravity":
            self.notes.append("a trigger_gravity is left out: gravity stays the same everywhere")
        if kind in SOLID_CLASSES and self._is_solid(e):
            self.solids += self._brushes(e)

    @staticmethod
    def _is_solid(e):
        kind = e["classname"]
        if kind == "func_brush":
            solidity = number(e, "solidity")
            return solidity == 2 or (solidity == 0 and not number(e, "startdisabled"))
        if kind == "momentary_rot_button":
            return not int(number(e, "spawnflags")) & 1
        return True

    def _lets_pass(self, e):
        """Whether a player who never got a name from the map triggers this."""
        found = self.filters.get(e.get("filtername", "").lower())
        if not e.get("filtername") or not found:
            return True
        if found["classname"] == "filter_activator_name":
            return bool(number(found, "negated"))
        return True

    def _volumes(self, kind, e, **more):
        parts = [Volume(kind, s[:2], **more) for s in self._brushes(e)]
        self.volumes += parts
        return parts

    def _destination(self, e):
        name = e.get("target", "").lower()
        if name not in self.destinations:
            self.notes.append(f"a {e['classname']} leads to {name!r}, which does not exist, and does nothing")
            return None
        return self.destinations[name]

    def _add_teleport(self, teleport):
        if teleport not in self.teleports:
            self.teleports.append(teleport)
        return self.teleports.index(teleport) + 1

    def _teleport(self, e):
        if not int(number(e, "spawnflags", 1)) & 1:
            return  # not for players
        if not self._lets_pass(e):
            self.notes.append(f"the teleport to {e.get('target')!r} needs a name that only a secret route gives, and is left out")
            return
        found = self._destination(e)
        if not found:
            return
        origin, yaw = found
        rule = {0: "keep", 1: "stop", 2: "keep_fall", 3: "redirect"}.get(int(number(e, "velocitymode")), "keep")
        target = self._add_teleport(Teleport(tuple(map(float, origin)), yaw, rule, turns_view=True))
        self._volumes("reset", e, target=target)

    def _block(self, e):
        found = self._destination(e)
        if not found:
            return
        origin, yaw = found
        turns = bool(number(e, "usedestinationangles"))
        rule = "stop" if number(e, "resetvelocityonteleport") else "redirect" if turns else "keep"
        target = self._add_teleport(Teleport(tuple(map(float, origin)), yaw, rule, turns_view=turns))
        if number(e, "landinglimit"):
            self.notes.append("hop blocks that count landings do not count them")
        for s in self._brushes(e):
            points, _ = solid.corners(*s[:2])
            lo, hi = points.min(axis=0), points.max(axis=0)
            # A thin layer on top: whoever stands on the block is in it.
            normals, dists, _ = solid.box((lo[0], lo[1], hi[2] - 1), (hi[0], hi[1], hi[2] + 2))
            self.volumes.append(Volume("linger", (normals, dists), param=(BLOCK_SECONDS, 0, 0), target=target))

    def _push(self, e):
        if not self._lets_pass(e):
            return
        pitch, yaw, _ = np.radians(vector(e.get("pushdir") or e.get("angles")))
        direction = np.array([np.cos(pitch) * np.cos(yaw), np.cos(pitch) * np.sin(yaw), -np.sin(pitch)])
        self._volumes("push", e, param=tuple(direction * number(e, "speed", 40)))

    def _multiple(self, e):
        slowed = {t[0] for k, t in e["outputs"] if k == "onstarttouch" and len(t) > 2 and t[1].lower() == "modifyspeed" and
                  vmt.number(t[2], 1) != 1}
        for other in self.entities:
            if other.get("classname") == "player_speedmod" and other.get("targetname") in slowed and int(number(other, "spawnflags")) & 4:
                self._volumes("no_jump", e)
        for key, action in e["outputs"]:
            words = " ".join(action[1:3]).lower()
            if "basevelocity" in words or "gravity" in words:
                self.notes.append(f"a trigger that changes the player's speed or gravity is left out ({words})")

    # ---- Portals ----

    def _make_portals(self):
        doors = {e.get("targetname", "").lower(): e for e in self.entities if e.get("classname") == "linked_portal_door"}
        for name, e in doors.items():
            partner = doors.get(e.get("partnername", "").lower())
            if partner is None or not number(e, "startactive"):
                continue
            origin, yaw = vector(e["origin"]), float(vector(e.get("angles"))[1])
            exit_, exit_yaw = vector(partner["origin"]), float(vector(partner.get("angles"))[1])
            half = number(e, "width", 64), number(e, "height", 64)
            facing = np.round([np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), 0], 6)
            side = np.array([-facing[1], facing[0], 0])
            up = np.array([0, 0, 1.0])
            opening = _oriented_box(origin, facing, side, up, -PORTAL_DEPTH, 0, *half)
            self.solids = [piece for s in self.solids for piece in cut(s, opening[:2])]
            # The player's middle has to pass the plane of the portal. The hull reaches 16 further.
            behind = _oriented_box(origin, facing, side, up, -PORTAL_DEPTH, -HULL_HALF * np.abs(facing).sum(), *half)
            turn = (180 + exit_yaw - yaw) % 360
            target = self._add_teleport(Teleport(tuple(map(float, exit_)), turn, from_=tuple(map(float, origin))))
            self.volumes.append(Volume("warp", behind[:2], target=target))
            self.portals.append(Portal(origin, yaw, *half, name, exit_))

    # ---- Timer ----

    def _timer(self):
        main = self.zones["zones"]["tracks"]["main"]["zones"]
        spawns, names = [], []
        for number_, segment in enumerate(main["segments"]):
            for i, checkpoint in enumerate(segment["checkpoints"]):
                stage = len(spawns)
                region = checkpoint["regions"][0]
                spawns.append(self._spawn(region, spawns))
                names.append((segment.get("name") or "", "stage" if i == 0 and len(main["segments"]) > 1 else
                              "start" if stage == 0 else "checkpoint"))
                for r in checkpoint["regions"]:
                    self._region("start" if stage == 0 else "checkpoint", r, stage)
                    if i == 0 and segment.get("limitStartGroundSpeed"):
                        self._region("speed_limit", r, param=(START_SPEED, 0, 0))
        for r in main["end"]["regions"]:
            self._region("finish", r)
        for r in self.zones["zones"].get("globalRegions", {}).get("cancel", []):
            self._region("cancel", r)
        return spawns, names

    def _region(self, kind, region, stage=0, param=(0, 0, 0)):
        for s in solid.prism(region["points"], region["bottom"], region["bottom"] + region["height"]):
            self.volumes.append(Volume(kind, s[:2], stage=stage, param=param))

    def _spawn(self, region, before):
        """Where a player who gives up at a checkpoint goes on: the place the map has for it, else the checkpoint."""
        named = self.destinations.get((region.get("teleDestTargetname") or "").lower())
        if named:
            return tuple(named[0]), named[1]
        points = np.array(region["points"], float)
        lo, hi = points.min(axis=0) - 64, points.max(axis=0) + 64
        inside = [d for d in self.destinations.values() if (d[0][:2] >= lo).all() and (d[0][:2] <= hi).all() and
                  region["bottom"] - 64 <= d[0][2] <= region["bottom"] + region["height"]]
        if inside:
            return tuple(inside[0][0]), inside[0][1]
        middle = points.mean(axis=0)
        # A surfer cannot start again from the middle of a stage. Where falls lead to the start, so does this.
        floor = None if self.surf else self._floor(middle, region["bottom"], region["height"])
        if floor is None:
            return before[-1] if before else (tuple(middle) + (region["bottom"],), 0.0)
        # Look on along the way that led here.
        came = middle - np.array(before[-1][0][:2]) if before else np.array([1.0, 0])
        return (*map(float, middle), floor + 1), float(np.round(np.degrees(np.arctan2(came[1], came[0])) / 90) * 90)

    def _floor(self, middle, bottom, height):
        """Height of the lowest floor under the middle of a zone."""
        heights = []
        for normals, dists, _ in self.solids:
            up = normals[:, 2] > 0.7
            if not up.any():
                continue
            i = int(np.argmax(np.where(up, normals[:, 2], 0)))
            z = (dists[i] - normals[i, :2] @ middle) / normals[i, 2]
            if bottom - 24 < z < bottom + height and (normals @ np.array([*middle, z - 0.1]) <= dists + 0.05).all():
                heights.append(float(z))
        return min(heights, default=None)


def _oriented_box(origin, facing, side, up, back, front, half_width, half_height):
    normals = np.array([facing, -facing, side, -side, up, -up], float)
    at = normals @ origin
    return normals, at + [front, -back, half_width, half_width, half_height, half_height], "stone"


def cut(piece, box):
    """What is left of a solid without the inside of a box, as convex pieces."""
    normals, dists, surface = piece
    inside = solid.tidy(np.vstack([normals, box[0]]), np.concatenate([dists, box[1]]))
    if inside is None or np.ptp(solid.corners(*inside)[0], axis=0).min() < 0.01:
        return [piece]
    left, n, d = [], normals, dists
    for bn, bd in zip(*box):
        outside = solid.tidy(np.vstack([n, -bn]), np.append(d, -bd))
        if outside is not None:
            left.append((*outside, surface))
        n, d = np.vstack([n, bn]), np.append(d, bd)
    return left
