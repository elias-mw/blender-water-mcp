"""The one water material, used by the open surface, ripples, wakes, stream, splashes and spray.

The formulas are in optics.py; this file turns them into shader nodes. Made for Cycles.

  reflection     Fresnel node with the index of [QF95], mirror blurred by unresolved slopes [CM54]
  refraction     Refraction node with the same index, tinted by exp(-K d), Beer-Lambert [PF97]
  d              real thickness of water behind each point, measured with a ray in the refracted direction
  scattering     diffuse colour pi R (1 - exp(-2 K d)), [G88] [L02] [M94] eq. 9a
  light below    daylight reaches the floor in straight lines, tinted by exp(-K d); no caustics (simplification)
  fine ripples   slopes too small for the mesh tilt the normal at random; each octave has the same share of
                 the slopes, as for a k^-4 height spectrum (made here)
  foam           diffuse, reflectance 55 % for fresh foam: Koepke 1984. The pattern is ARTISTIC
  wind patches   ARTISTIC: between gusts the water is smoother, so slopes shrink there to as little as a quarter
  bubble haze    ARTISTIC amount: bubbles half a metre down give foam's light back after 1 m of water, exp(-K 1 m)
  air            ARTISTIC: streams and splashes carry air. It roughens their skin; its white lies in the water, below
                 the same mirroring skin, and is tinted by exp(-K 1 m) like all light that comes out of this water
  air bubbles    clear spheres with the index 1 / n, since here the water is outside
"""
import math

import bpy

from . import liquid_box, optics, settings

TAG = "realistic_water_look"   # marks the plugin's own materials
FOAM, CREST, REST = "water_foam", "water_crest", "water_rest"   # vertex attributes
AIR = "water_air"              # vertex attribute of the liquid: share of air in streams and splashes
VERSION = 8                    # raise it when the nodes change; older materials are then built again
GAP = "water_gap"              # vertex attribute: metres down to the hidden sheet of the other water, -1 without one
FAR = 1000.0                   # m, length of the thickness ray; beyond it water counts as bottomless
NOISE_SPREAD = 0.155           # standard deviation of one octave of Blender's noise colour (measured)
FOAM_SPREAD = 0.11             # the same for the foam noise with its octaves (measured)
LACE = 0.8                     # ARTISTIC: even the densest foam keeps holes; at 1 it closes to a flat white sheet


class _Tree:
    """Short notation for building nodes. Inputs may be numbers, tuples or sockets."""

    def __init__(self, material):
        if material.node_tree is None:
            material.use_nodes = True
        self.tree = material.node_tree
        self.tree.nodes.clear()

    def add(self, kind, *inputs, name="", **props):
        node = self.tree.nodes.new("ShaderNode" + kind)
        for key, value in props.items():
            setattr(node, key, value)
        if name:
            node.name = node.label = name
        for index, value in enumerate(inputs):
            if value is not None:
                self.put(node.inputs[index], value)
        return node

    def put(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        elif socket.type == "RGBA" and len(value) == 3:
            socket.default_value = (*value, 1)
        else:
            socket.default_value = value

    def value(self, name):
        return (self.tree.nodes.get(name) or self.add("Value", name=name)).outputs[0]

    def triple(self, name):
        return (self.tree.nodes.get(name) or self.add("CombineXYZ", name=name)).outputs[0]

    def math(self, operation, a, b=0.0, c=0.0, clamp=False):
        return self.add("Math", a, b, c, operation=operation, use_clamp=clamp).outputs[0]

    def vector(self, operation, a, b=None, scale=None):
        node = self.add("VectorMath", a, b, operation=operation)
        if scale is not None:
            self.put(node.inputs["Scale"], scale)
        return node.outputs["Value" if operation in ("DOT_PRODUCT", "LENGTH") else "Vector"]

    def attribute(self, name, output="Fac"):
        return self.add("Attribute", attribute_name=name).outputs[output]

    def mix(self, factor, a, b):
        return self.add("MixShader", factor, a, b).outputs[0]

    def plus(self, a, b):
        return self.add("AddShader", a, b).outputs[0]


def _build(material, spray):
    t = _Tree(material)
    place, light = t.add("NewGeometry"), t.add("LightPath")
    position, incoming, behind = place.outputs["Position"], place.outputs["Incoming"], place.outputs["Backfacing"]
    ior, attenuate, blur = t.value("ior"), t.triple("transmittance_1m"), t.value("blur")

    # Fine ripples: a random, zero-mean tilt of the normal.
    noise = t.add("TexNoise", position, t.value("ripple_clock"), t.value("ripple_scale"), t.value("ripple_octaves"),
                  1.0, 2.0, noise_dimensions="4D")
    tilt = t.vector("SCALE", t.vector("SUBTRACT", noise.outputs["Color"], (0.5, 0.5, 0.5)), scale=t.value("ripple_tilt"))
    air = None
    if not spray:   # water full of air has a torn skin; the pattern falls with the water
        air = t.attribute(AIR)
        falling = t.vector("ADD", t.vector("MULTIPLY", position, (1.0, 1.0, 0.35)),
                           t.add("CombineXYZ", 0.0, 0.0, t.value("air_clock")).outputs[0])
        torn = t.add("TexNoise", falling, None, t.value("air_scale"), 6.0, 0.65, 2.0, noise_dimensions="3D")
        rough = t.vector("SUBTRACT", torn.outputs["Color"], (0.5, 0.5, 0.5))
        tilt = t.vector("ADD", tilt, t.vector("SCALE", rough, scale=t.math("MULTIPLY", air, 1.6)))
    leaning = t.vector("ADD", place.outputs["Normal"], tilt)
    if not spray:   # adding k times "up" divides every slope by 1 + k
        gusts = t.add("TexNoise", t.vector("MULTIPLY", position, (0.05, 0.11, 0.0)), t.value("gust_clock"), 1.0, 3.0, 0.5, 2.0,
                      noise_dimensions="4D").outputs["Fac"]
        lull = t.math("DIVIDE", t.math("SUBTRACT", 0.60, gusts), 0.20, clamp=True)
        up = t.math("MULTIPLY", t.math("MULTIPLY", lull, t.value("wind_patches")), 3.0)
        up = t.math("MULTIPLY", up, t.math("SUBTRACT", 1.0, t.math("MULTIPLY", behind, 2.0)))
        leaning = t.vector("ADD", leaning, t.add("CombineXYZ", 0.0, 0.0, up).outputs[0])
    normal = t.vector("NORMALIZE", leaning)
    # A tilt past the line of sight cannot be seen: mirror it back, so distant slopes keep their variety.
    away = t.math("MAXIMUM", t.math("SUBTRACT", 0.02, t.vector("DOT_PRODUCT", normal, incoming)), 0.0)
    normal = t.vector("NORMALIZE", t.vector("ADD", normal, t.vector("SCALE", incoming, scale=t.math("MULTIPLY", away, 2.0))))

    if spray:   # drops are too small to absorb anything
        left, body_colour = (1.0, 1.0, 1.0), None
        bubble = t.math("COMPARE", t.attribute("water_kind"), 2.0, 0.1)
        ior = t.math("POWER", ior, t.math("SUBTRACT", 1.0, t.math("MULTIPLY", bubble, 2.0)))
    else:
        thickness = _thickness(t, position, incoming, normal, ior)
        inside = t.vector("POWER", attenuate, t.add("CombineXYZ", thickness, thickness, thickness).outputs[0])
        filled = t.vector("SUBTRACT", (1, 1, 1), t.vector("MULTIPLY", inside, inside))
        front = t.math("SUBTRACT", 1.0, behind)
        body_colour = t.vector("SCALE", t.vector("MULTIPLY", t.triple("deep_colour"), filled), scale=front)
        # Seen from below the light has already been dimmed on its way, so only the way in counts.
        left = t.vector("ADD", t.vector("SCALE", inside, scale=front), t.add("CombineXYZ", behind, behind, behind).outputs[0])
        haze = t.math("MULTIPLY", t.math("MULTIPLY", t.math("POWER", t.attribute(FOAM), 0.7), t.value("foam_haze"), clamp=True), front)
        body_colour = t.vector("ADD", body_colour, t.vector("SCALE", t.vector("MULTIPLY", t.triple("foam_colour"), attenuate), scale=haze))
        left = t.vector("SCALE", left, scale=t.math("SUBTRACT", 1.0, haze))

    through = t.add("BsdfRefraction", left, blur, ior, normal, distribution="GGX").outputs[0]
    if body_colour is not None:
        # The glow comes from the water below, not from the skin, so it does not follow the small waves.
        through = t.plus(through, t.add("BsdfDiffuse", body_colour, 0.0, (0, 0, 1)).outputs[0])
        crest = t.vector("SCALE", t.triple("crest_colour"), scale=t.math("MULTIPLY", t.attribute(CREST), front))
        through = t.plus(through, t.add("BsdfTranslucent", crest).outputs[0])
    # White from air and mist belongs to the water: it lies below the mirror and has the water's tint.
    milk = t.vector("MULTIPLY", t.triple("foam_colour"), attenuate)
    cloudy = t.mix(0.3, t.add("BsdfDiffuse", milk, 1.0, normal).outputs[0], t.add("BsdfTranslucent", milk, normal).outputs[0])
    if spray:
        share = _foam_mask(t, spray)
    else:   # streaks cover about 40 % at air 0.55 and nearly everything at 1; some water always shows through
        share = t.math("DIVIDE", t.math("SUBTRACT", torn.outputs["Fac"],
                                        t.math("SUBTRACT", 0.72, t.math("MULTIPLY", air, 0.5))), 0.22, clamp=True)
        share = t.math("MULTIPLY", share, t.math("MULTIPLY", air, 1.4, clamp=True))
        share = t.math("MULTIPLY", share, 0.8)
    through = t.mix(share, through, cloudy)
    mirror = t.add("BsdfAnisotropic", (1, 1, 1), blur, distribution="GGX")
    t.put(mirror.inputs["Normal"], normal)
    water = t.mix(t.add("Fresnel", ior, normal).outputs[0], through, mirror.outputs[0])

    # Foam follows the fine ripples too, otherwise it lies on the water like a flat sticker.
    if not spray:
        white = t.add("BsdfDiffuse", t.triple("foam_colour"), 1.0, normal).outputs[0]
        water = t.mix(_foam_mask(t, spray), water, white)

    # Light on its way to the floor passes straight through. Rays from the floor are treated the same way,
    # otherwise the sky would light the floor twice.
    dimmed = (1.0, 1.0, 1.0)
    if not spray:
        length = light.outputs["Ray Length"]
        dim = t.vector("POWER", attenuate, t.add("CombineXYZ", length, length, length).outputs[0])
        dimmed = t.vector("ADD", t.vector("SCALE", dim, scale=behind),
                          t.vector("SCALE", (1, 1, 1), scale=t.math("SUBTRACT", 1.0, behind)))
    clear = t.add("BsdfTransparent", dimmed).outputs[0]
    straight = t.math("MAXIMUM", light.outputs["Is Shadow Ray"], t.math("MULTIPLY", light.outputs["Is Diffuse Ray"], behind))
    t.add("OutputMaterial", t.mix(straight, water, clear))
    if not spray:
        liquid_box.add_seam(material)


def _thickness(t, position, incoming, normal, ior):
    """Metres of water along the refracted ray, up to the floor, an object, or the far side of the water."""
    ray = t.add("VectorMath", t.vector("SCALE", incoming, scale=-1.0), normal, operation="REFRACT")
    t.put(ray.inputs["Scale"], t.math("DIVIDE", 1.0, ior))
    ray = ray.outputs["Vector"]

    def cast(start):
        node = t.add("Raycast", start, ray, FAR)
        hit = node.outputs["Is Hit"]
        length = t.math("ADD", t.math("MULTIPLY", hit, node.outputs["Hit Distance"]),
                        t.math("MULTIPLY", t.math("SUBTRACT", 1.0, hit), FAR))
        return node, length
    first, near = cast(t.vector("ADD", position, t.vector("SCALE", ray, scale=0.0005)))
    # At the join the hidden sheet of the other water lies GAP below. A hit that close is that sheet, not the
    # floor: look past it once. A refracted ray is at most 1.5 times as long as it is deep; 2 allows for slopes.
    # (Asking the hit surface itself for an attribute gives 0 in Cycles 5.3.1.)
    gap = t.attribute(GAP)
    close = t.math("LESS_THAN", near, t.math("ADD", t.math("MULTIPLY", gap, 2.0), 0.002))
    entering = t.math("LESS_THAN", t.vector("DOT_PRODUCT", first.outputs["Hit Normal"], ray), 0.0)
    water = t.math("MULTIPLY", close, t.math("GREATER_THAN", gap, -0.5))
    past = t.vector("ADD", position, t.vector("SCALE", ray, scale=t.math("ADD", near, 0.002)))
    _, beyond = cast(past)
    return t.math("ADD", near, t.math("MULTIPLY", t.math("MULTIPLY", entering, water), beyond))


def _foam_mask(t, spray):
    """Share of white at a point. The amount from foam.py is turned into patches with holes. ARTISTIC pattern."""
    if spray:   # kinds: 0 spray, 1 foam, 2 bubbles
        kind = t.attribute("water_kind")
        half = t.math("MULTIPLY", t.math("COMPARE", kind, 1.0, 0.1), 0.5)      # floating foam is half as white again
        return t.math("ADD", t.value("spray_white"), t.math("MULTIPLY", half, t.math("SUBTRACT", 1.0, t.value("spray_white"))))
    amount = t.attribute(FOAM)
    along = t.add("Mapping", t.attribute(REST, "Vector"), vector_type="TEXTURE", name="foam_mapping").outputs[0]
    noise = t.add("TexNoise", along, None, 1.0, 6.0, 0.6, 2.0, noise_dimensions="3D")
    bent = t.vector("ADD", along, t.vector("SCALE", noise.outputs["Color"], scale=0.6))
    cells = t.add("TexVoronoi", bent, None, 2.2, feature="DISTANCE_TO_EDGE").outputs["Distance"]
    spread = t.math("ADD", t.math("DIVIDE", t.math("SUBTRACT", noise.outputs["Fac"], 0.5), 4 * FOAM_SPREAD), 0.5)
    # Few cell walls, or the foam looks like a stamped net; a broad noise makes some patches dense and others thin.
    level = t.math("ADD", t.math("MULTIPLY", spread, 0.75), t.math("MULTIPLY", t.math("MULTIPLY", cells, 4.0, clamp=True), 0.25), clamp=True)
    broad = t.add("TexNoise", along, None, 0.21, 3.0, 0.5, 2.0, noise_dimensions="3D").outputs["Fac"]
    level = t.math("ADD", level, t.math("MULTIPLY", t.math("SUBTRACT", broad, 0.5), 1.2))
    soft = t.value("foam_softness")
    # Fine bubbles break up the rims of the patches.
    bubbles = t.add("TexNoise", along, None, 9.0, 4.0, 0.7, 2.0, noise_dimensions="3D").outputs["Fac"]
    level = t.math("ADD", level, t.math("MULTIPLY", t.math("SUBTRACT", bubbles, 0.5), 0.7))
    raised = t.math("SUBTRACT", t.math("MULTIPLY", t.math("MULTIPLY", amount, LACE), t.math("ADD", soft, 1.0)), level)
    patch = t.math("DIVIDE", raised, soft, clamp=True)
    # Fading foam gets thin: water shows through where little is left.
    thick = t.math("ADD", t.math("MULTIPLY", amount, 1.2), 0.15, clamp=True)
    uneven = t.math("ADD", t.math("MULTIPLY", bubbles, 1.6), 0.2, clamp=True)      # mean 1 before clamping
    return t.math("MULTIPLY", t.math("MULTIPLY", patch, thick), uneven)


# ---------------------------------------------------------------- the scene's materials

def material_for(scene, spray=False):
    """The scene's own water or spray material, made if needed."""
    kind = "spray" if spray else "water"
    found = next((m for m in bpy.data.materials if m.get(TAG) == kind and m.get("water_scene") == scene), None)
    if found is None:
        found = bpy.data.materials.new("Water_Spray_Look" if spray else "Water_Look")
        found[TAG], found["water_scene"] = kind, scene
        _build(found, spray)
        found["look_version"] = VERSION
        found.diffuse_color = (0.85, 0.9, 0.92, 1) if spray else (0.05, 0.22, 0.30, 1)
    return found


def numbers(scene, field, t):
    """Everything the material needs, computed from the settings."""
    root = settings.root(scene)
    look, foam, w = root.look, root.foam, root.waves
    absorb, back = optics.coefficients(look.dissolved, look.turbidity, look.particle_slope, look.absorption)
    deep = [min(look.scattering * c, 1.0) for c in optics.deep_colour(absorb, back)]
    top = max(deep) or 1.0
    # Slopes the mesh does not show: the measured total minus what its waves already have.
    longest = max(field.shortest_wave if field else 1.0, 2 * look.fine_ripple_size)
    missing = 0.0
    if field and w.spectrum != "SINGLE":
        missing = max(optics.slope_variance(w.wind_speed) - field.slope_variance, 0.0) * look.fine_ripples ** 2
    octaves = math.log2(longest / look.fine_ripple_size)
    tilted = missing * (1 - look.blur_share)
    return {
        "ior": optics.refractive_index(look.temperature, look.salinity),
        "transmittance_1m": [math.exp(-k) for k in optics.attenuation(absorb, back)],
        "deep_colour": deep,
        "crest_colour": [0.25 * look.crest_glow * c / top for c in deep],
        # GGX width^2 = mean square slope; Blender's roughness is the square root of the width.
        "blur": min((missing * look.blur_share) ** 0.25, 1.0),
        "ripple_scale": 1 / longest, "ripple_octaves": octaves,
        # Half the variance in each of two directions; octaves of equal size average to spread / sqrt(count).
        "ripple_tilt": math.sqrt(tilted / 2) * math.sqrt(octaves + 1) / NOISE_SPREAD,
        "ripple_clock": t * math.sqrt(root.shared.gravity / (2 * math.pi * longest)),   # c / length, deep water
        "foam_colour": [foam.brightness] * 3, "foam_softness": max(foam.softness, 0.01),
        "spray_white": look.spray_whiteness, "foam_haze": foam.haze,
        "wind_patches": look.wind_patches, "gust_clock": 0.04 * t,
        "air_scale": 2 / foam.pattern_size, "air_clock": t % 1000.0,
        "foam_mapping": (math.radians(w.wind_direction), foam.pattern_size, foam.streaks),
    }


def update(scene, field, t):
    """Write the present numbers into the scene's materials. Cheap, so it runs at every frame."""
    found = numbers(scene, field, t)
    for material in bpy.data.materials:
        if TAG not in material or material.get("water_scene") != scene:
            continue
        if material.get("look_version") != VERSION:
            _build(material, material[TAG] == "spray")
            material["look_version"] = VERSION
        for name, value in found.items():
            node = material.node_tree.nodes.get(name)
            if node is None:
                continue
            if name == "foam_mapping":
                angle, size, streaks = value
                _set(node.inputs["Rotation"], (0, 0, angle))
                _set(node.inputs["Scale"], (size * streaks, size, size))
            elif isinstance(value, list):
                for socket, number in zip(node.inputs, value):
                    _set(socket, number)
            else:
                _set(node.outputs[0], value)


def _set(socket, value):
    now = socket.default_value
    same = all(abs(a - b) < 1e-9 for a, b in zip(now, value)) if isinstance(value, tuple) else abs(now - value) < 1e-9
    if not same:
        socket.default_value = value
