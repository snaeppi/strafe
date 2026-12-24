"""What no file format says: how bright a map should look here, and what stands in for things it lacks."""

import dataclasses

import numpy as np

import look


@dataclasses.dataclass
class Recipe:
    title: str = ""
    exposure: float = 1.0
    steadiness: float = 0.0    # 1: dark views do not open the exposure, so glowing colours keep their hue
    light: float = 1.0         # on the map's own light
    sky: tuple = ("cumulus", None, 1.0)  # ours, for a sky the map lacks: name, azimuth of its sun, brightness
    sky_light: float = 1.0
    glow: float = 1.0          # on unlit surfaces
    fog: float = 1.0
    fog_height: float = 0.0
    fog_falloff: float = 1e-4
    relight: bool = False      # our own light instead of the map's
    view: tuple = ()           # x, y, z, yaw and pitch of the thumbnail

    def adjust(self, looks):
        for m in looks:
            m.emissive = tuple(e * self.glow for e in m.emissive)


RECIPES = {
    "bhop_eazy": Recipe("Eazy", exposure=0.8, relight=True,
                        view=(37, -298, 187, 11, 0)),
    "bhop_blue_shade": Recipe("Blue Shade", exposure=1.5, sky_light=0.4, relight=True,
                              view=(2713, -2217, 245, 100, 12)),
    "bhop_emevaelx3": Recipe("Emevael x3", exposure=1.9, relight=True,
                             view=(-3422, -4198, -310, -65, 13)),
    "bhop_egyptian_balls": Recipe("Egyptian Balls", exposure=1.8, sky_light=0.6, relight=True,
                                  view=(-10881, -6589, -3344, 165, 5)),
    "surf_kitsune": Recipe("Kitsune", exposure=1.8, glow=0.75, steadiness=1.0,
                           view=(-10935, -13746, -2246, 82, 16)),
    "surf_boreas": Recipe("Boreas", exposure=1.3, fog=0.75,
                          view=(12885, -11227, 14227, 94, 20)),
    "surf_cyberwave": Recipe("Cyberwave", exposure=1.0, steadiness=1.0,
                             view=(0, -3400, 11700, 90, 8)),
    "surf_deathstar": Recipe("Deathstar", exposure=2.0,
                             view=(-4479, -295, 9143, 1, 5)),
}


def of(name):
    return RECIPES.get(name) or Recipe(title_from(name))


def title_from(name):
    """'surf_two_words' is Two Words."""
    return " ".join(word.capitalize() for word in name.split("_")[1:]) or name


# Words in a texture's name, and which of our own materials comes closest.
CLOSEST = (("tile", "ramp_tile"), ("metal", "aluminium"), ("steel", "aluminium"), ("marble", "marble"), ("wood", "oak"), ("crate", "oak"),
           ("plaster", "plaster"), ("cobble", "rock"), ("rock", "rock"), ("cliff", "rock"), ("floor", "concrete_floor"),
           ("concrete", "concrete_panel"))


class StandIn:
    """Our own materials for textures that a map expects the game to have."""

    def __init__(self, folder, pictures):
        self.folder, self.pictures, self.built = folder, pictures, {}

    def __call__(self, name, mean):
        import export
        import library
        import textures
        own = next((m for word, m in CLOSEST if word in name), "plaster")
        if own not in self.built:
            files = []
            for path, kind in zip(textures.build(own), ("rgba8_srgb", "rgba8_linear", "rgba8_linear")):
                export.link(path, self.folder / path.name)
                files.append(self.pictures.link(path.name, 2048, 2048, kind))
            import images
            average = look.to_linear(images.read(textures.build(own)[0])).mean(axis=(0, 1))
            self.built[own] = files, average
        files, average = self.built[own]
        tint = np.clip(np.array(mean) / np.maximum(average, 0.02), 0, 3)
        return look.Look(f"{own}_for_{name.split('/')[-1]}", color=(*map(float, tint), 1.0), roughness=1.0, metallic=1.0,
                         color_map=files[0], normal_map=files[1], orm_map=files[2], tile=library.LIBRARY[own].tile)
