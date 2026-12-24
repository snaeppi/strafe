"""The material library: which texture sets exist and how large they are. textures.py paints them."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    tile: float   # units covered by one 2048-pixel repeat
    surface: str  # sound set
    about: str


LIBRARY = {
    "concrete_panel": Entry(256, "stone", "smooth cast concrete, 128 x 64 panels, tie holes"),
    "concrete_board": Entry(256, "stone", "board-formed concrete, 8-unit horizontal boards"),
    "concrete_floor": Entry(256, "stone", "polished concrete, saw cuts every 128"),
    "travertine": Entry(256, "stone", "honed vein-cut travertine slabs, 128 x 64"),
    "plaster": Entry(256, "stone", "white trowelled plaster"),
    "basalt": Entry(256, "stone", "dark honed basalt slabs, 64 x 64"),
    "rock": Entry(512, "stone", "layered grey cliff rock, for mesh rocks and far scenery"),
    "terrazzo": Entry(256, "stone", "cream terrazzo with coloured marble chips, brass dividers every 128"),
    "marble": Entry(256, "stone", "polished white marble slabs, 128 x 128"),
    "oak": Entry(192, "wood", "oiled oak boards, 12 wide, running along u"),
    "brass": Entry(128, "metal", "brushed brass, brushed along u"),
    "steel": Entry(128, "metal", "white satin paint on steel, meant to be coloured"),
    "aluminium": Entry(128, "metal", "bead-blasted anodised aluminium, meant to be coloured"),
    "ramp_tile": Entry(256, "stone", "white ceramic, joints every 32 and bolder every 128, for surf ramps"),
    "glazed_tile": Entry(128, "stone", "handmade glossy blue tiles, 8 x 8"),
}
