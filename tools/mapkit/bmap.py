"""Writer for the .bmap format declared in core/include/bhop/bmap.h. Pure standard library."""

import struct

MAGIC, VERSION = 0x50414D42, 1
NO_TEXTURE = 0xFFFFFFFF
PRESET = {"stock": 0, "bhop": 1, "surf": 2}
SURFACE = {"stone": 0, "metal": 1, "glass": 2, "wood": 3}
VOLUME = {"start": 0, "finish": 1, "checkpoint": 2, "reset": 3, "linger": 4, "push": 5,
          "warp": 6, "cancel": 7, "no_jump": 8, "speed_limit": 9}
VELOCITY = {"keep": 0, "stop": 1, "keep_fall": 2, "redirect": 3}
TELEPORT_TURNS_VIEW = 1
FORMAT = {"rgba8_srgb": 0, "rgba8_linear": 1, "rgba16f": 2}
MATERIAL_WATER, MATERIAL_GLASS, MATERIAL_TWO_SIDED = 1, 2, 4
MATERIAL_CUTOUT, MATERIAL_PAINT, MATERIAL_VERTEX_LIGHT, MATERIAL_TWO_LAYERS, MATERIAL_POOL, MATERIAL_SHADOW_ONLY = 8, 16, 32, 64, 128, 256

# tag -> (struct layout, fields in order). A field with n values is given as a sequence.
LAYOUT = {
    "META": ("<64s64sII6f", ["name", "title", "preset", "stage_count", "bounds"]),
    "PLAN": ("<3ff", ["normal", "distance"]),
    "BRSH": ("<4I", ["first_plane", "plane_count", "surface", "flags"]),
    "VOLU": ("<4I3fI", ["first_plane", "plane_count", "kind", "stage", "param", "target"]),
    "SPWN": ("<3ff", ["origin", "yaw"]),
    "TELE": ("<3ff3f5I", ["origin", "yaw", "from", "velocity", "flags", "reserved"]),
    "RULE": ("<f3I", ["max_velocity", "reserved"]),
    "VERT": ("<3f3f4f2f2f", ["position", "normal", "tangent", "uv", "lightmap_uv"]),
    "INDX": ("<I", ["index"]),
    "DRAW": ("<4I6f", ["first_index", "index_count", "material", "reserved", "bounds"]),
    "MATL": ("<64s4f3ffff4III", ["name", "base_color", "emissive", "roughness", "metallic",
                                 "normal_scale", "textures", "flags", "reserved"]),
    "TEXR": ("<96s4I", ["file", "width", "height", "layers", "format"]),
    "ENVI": ("<3ff3ff3fffffIIf2I", ["sun_direction", "sun_angular_radius", "sun_radiance",
                                   "exposure", "fog_color", "fog_density", "fog_height",
                                   "fog_falloff", "water_height", "lightmap_texture",
                                   "sky_texture", "steadiness", "reserved"]),
    "PROB": ("<3ff6f", ["position", "reserved", "influence"]),
    "NODE": ("<3ff2i", ["normal", "distance", "children"]),
    "SEEN": ("<I", ["bits"]),
}
SIZE = {"META": 160, "PLAN": 16, "BRSH": 16, "VOLU": 32, "SPWN": 16, "TELE": 48, "RULE": 16, "VERT": 56, "INDX": 4,
        "DRAW": 40, "MATL": 128, "TEXR": 112, "ENVI": 80, "PROB": 40, "NODE": 24, "SEEN": 4}
for _tag, (_fmt, _) in LAYOUT.items():
    assert struct.calcsize(_fmt) == SIZE[_tag], _tag


def pack(tag, record):
    fmt, fields = LAYOUT[tag]
    assert set(record) <= set(fields), f"{tag}: unknown fields {set(record) - set(fields)}"
    values = []
    for field in fields:
        value = record.get(field, 0) if field in ("reserved", "flags", "target", "steadiness") else record[field]
        if isinstance(value, str):
            value = value.encode()
        if field == "reserved" and tag in ("ENVI", "TELE", "RULE"):
            value = (0, 0) if tag == "ENVI" else (0, 0, 0)
        values.extend(value) if isinstance(value, (tuple, list)) else values.append(value)
    return struct.pack(fmt, *values)


def write(path, chunks):
    """chunks: {tag: list of records, or bytes already in the chunk's layout}"""
    payloads = []
    for tag, data in chunks.items():
        blob = data if isinstance(data, (bytes, bytearray)) else b"".join(pack(tag, r) for r in data)
        assert len(blob) % SIZE[tag] == 0, tag
        payloads.append((tag, blob))
    offset = 16 + 24 * len(payloads)
    head = struct.pack("<4I", MAGIC, VERSION, len(payloads), 0)
    body = b""
    for tag, blob in payloads:
        pad = -(offset + len(body)) % 16
        body += bytes(pad)
        head += struct.pack("<4sIQQ", tag.encode(), len(blob) // SIZE[tag], offset + len(body), len(blob))
        body += blob
    with open(path, "wb") as f:
        f.write(head + body)
