"""A very simple scene: water over a sloping floor, plain objects, camera, daylight.

A ball drops into still water, then a small boat passes. The post and the block
stand still and reflect the ripples. A stream pours beside the ball; the ball and
the stream splash once the liquid is simulated (api.simulate_liquid).

arrange() shows the objects, sky and camera that belong to a preset; a small
pool replaces the lake for the pouring preset.

The middle of the water is left free. Water_DropPoint marks where an object can
be dropped or start moving, Water_SpoutPoint where a stream can pour from.
"""
import math
from random import Random

import bmesh
import bpy
from mathutils import Vector, noise

from . import settings, surface

FLOOR_SLOPE = 12.0       # degrees; the floor rises along +Y and becomes a beach at the far side
FLOOR_SIZE = 90.0        # m
OBJECT_BOTTOM = -30.0    # m; objects reach below any floor used here

BALL = {"radius": 0.5, "density": 400.0, "release": 12}        # m, kg/m3, frame
BOAT = {"start": (-13.0, -10.5), "speed": 2.2, "leaves": 48}    # m, m/s, frame


def create():
    scene = bpy.data.scenes.new("Water Test")
    if bpy.context.window:
        bpy.context.window.scene = scene
    scene.frame_start, scene.frame_end = 1, 240
    scene.render.fps = 24
    scene.frame_set(1)
    settings.write(scene, {"waves.enabled": False, "ripples.reflect_objects": True,
                           "ripples.smallest_ripple": 0.5})   # shorter ones would be too steep and break

    surface.create(scene)
    group = surface.collection(scene)

    depth = settings.root(scene).shared.depth
    floor = _box(group, "Water_Floor", (0, 0, -depth), (4 * FLOOR_SIZE, FLOOR_SIZE, 0.4), (0.55, 0.45, 0.30),
                 tilt=math.radians(FLOOR_SLOPE), top_at_origin=True)
    floor[surface.ROLE] = "floor"
    _sand(floor.data.materials[0], (0.52, 0.43, 0.29), (0.33, 0.26, 0.17))
    _shore(group, floor)
    post = _pillar(group, "Water_Post", (-6.0, 1.0), radius=0.6, top=4.0, colour=(0.75, 0.16, 0.08))
    block = _box(group, "Water_Block", (7.0, 5.0, 2.5), (3.0, 3.0, 2.5 - OBJECT_BOTTOM), (0.70, 0.70, 0.68),
                 turn=math.radians(25), top_at_origin=True)
    post.realistic_water.reflects_ripples = block.realistic_water.reflects_ripples = True
    _marker(group, "Water_DropPoint", "drop_point", (0.0, -4.0, 3.0))
    _marker(group, "Water_SpoutPoint", "spout_point", (2.0, -4.0, 1.3))
    _pipe(group, "Water_Pipe", (2.0, -4.0, 1.27), inner=0.115, outer=0.135, length=1.5, colour=(0.35, 0.36, 0.38))

    _dropped_ball(scene, group, (0.0, -4.0, 3.0))
    _moving_boat(scene, group)

    camera = bpy.data.objects.new("Water_Camera", bpy.data.cameras.new("Water_Camera"))
    camera.data.lens = 32
    camera.location = (0.0, -27.0, 7.0)
    camera.rotation_euler = (math.radians(77), 0, 0)
    group.objects.link(camera)
    scene.camera = camera
    _daylight(scene, group)
    _pool(group)
    scene[MARK] = True
    for obj in scene.objects:
        if obj.get(surface.ROLE) not in ("surface", "distance", "liquid", "spray"):
            obj[MARK] = obj.name.split(".")[0]
    settings.write(scene, arrange(scene, "still_water"))

    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    # Light crosses many clear drops in a splash. Blender's own limits (12, 8 and 4) cut it off there and paint them dark.
    scene.cycles.max_bounces = scene.cycles.transmission_bounces = 48
    scene.cycles.transparent_max_bounces, scene.cycles.glossy_bounces = 64, 12
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    surface.refresh(scene)
    return scene


def _material(name, colour, roughness=0.8):
    material = bpy.data.materials.new(name)
    shader = _nodes(material).nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1)
    shader.inputs["Roughness"].default_value = roughness
    return material


def _nodes(material):
    if material.node_tree is None:
        material.use_nodes = True
    return material.node_tree


def _mesh_object(group, name, vertices, faces, colour):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(_material(name, colour))
    obj = bpy.data.objects.new(name, mesh)
    group.objects.link(obj)
    return obj


def _box(group, name, location, size, colour, tilt=0.0, turn=0.0, top_at_origin=False):
    x, y, z = (s / 2 for s in size)
    low, high = (-size[2], 0) if top_at_origin else (-z, z)
    corners = [(-x, -y), (x, -y), (x, y), (-x, y)]
    vertices = [(*c, low) for c in corners] + [(*c, high) for c in corners]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)]
    obj = _mesh_object(group, name, vertices, faces, colour)
    obj.location, obj.rotation_euler = location, (tilt, 0, turn)
    return obj


def _prism(group, name, outline, low, high, colour):
    """Upright body with the given outline, anticlockwise."""
    n = len(outline)
    vertices = [(*c, low) for c in outline] + [(*c, high) for c in outline]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
    return _mesh_object(group, name, vertices, faces, colour)


def _pillar(group, name, xy, radius, top, colour, sides=48):
    ring = [(radius * math.cos(2 * math.pi * i / sides), radius * math.sin(2 * math.pi * i / sides))
            for i in range(sides)]
    obj = _prism(group, name, ring, OBJECT_BOTTOM, top, colour)
    obj.location = (*xy, 0)
    return obj


def _pipe(group, name, place, inner, outer, length, colour, sides=48):
    """Open upright tube that shows where the stream comes from. It takes no part in the simulation."""
    rings = [(r * math.cos(2 * math.pi * i / sides), r * math.sin(2 * math.pi * i / sides), z)
             for r, z in ((outer, 0), (outer, length), (inner, length), (inner, 0)) for i in range(sides)]
    faces = [(a * sides + i, a * sides + (i + 1) % sides, (a + 1) % 4 * sides + (i + 1) % sides, (a + 1) % 4 * sides + i)
             for a in range(4) for i in range(sides)]
    pipe = _mesh_object(group, name, rings, faces, colour)
    pipe.location = place
    return pipe


def _keyframe(obj, axis, positions):
    """One key per frame from frame 1."""
    for frame, value in enumerate(positions, start=1):
        obj.location[axis] = value
        obj.keyframe_insert("location", index=axis, frame=frame)
    obj.location[axis] = positions[0]


def _dropped_ball(scene, group, start):
    mesh = bpy.data.meshes.new("Water_Ball")
    shape = bmesh.new()
    bmesh.ops.create_uvsphere(shape, u_segments=48, v_segments=24, radius=BALL["radius"])
    shape.to_mesh(mesh)
    shape.free()
    mesh.shade_smooth()
    # Striped, so that it is seen as a ball: a plain one was mistaken for a lump of water.
    mesh.materials.append(_material("Water_Ball", (0.62, 0.03, 0.03), roughness=0.35))
    mesh.materials.append(_material("Water_Ball_White", (0.80, 0.80, 0.78), roughness=0.35))
    mesh.polygons.foreach_set("material_index", [int(math.atan2(f.center.y, f.center.x) // (math.pi / 4)) % 2 for f in mesh.polygons])
    ball = bpy.data.objects.new("Water_Ball", mesh)
    group.objects.link(ball)
    ball.location = start
    ball.realistic_water.makes_ripples = ball.realistic_water.splashes = True
    _keyframe(ball, 2, _ball_heights(scene, start[2]))


def _ball_heights(scene, z):
    """Height of a floating ball at each frame: weight, buoyancy, drag and added mass 1/2.

    Textbook mechanics for a believable drop, not one of the plugin's water formulas.
    """
    radius, ratio, gravity = BALL["radius"], BALL["density"] / 1000.0, 9.81
    speed, small, heights = 0.0, 50, []
    for frame in range(1, scene.frame_end + 1):
        heights.append(z)
        for _ in range(small if frame >= BALL["release"] else 0):
            sunk = min(max((radius - z) / (2 * radius), 0.0), 1.0)
            wet = sunk ** 2 * (3 - 2 * sunk)                              # share of the ball's volume
            drag = 0.375 * 0.5 * speed * abs(speed) / radius * wet + 1.5 * speed * wet
            speed += (-ratio * gravity + wet * gravity - drag) / (ratio + 0.5 * wet) / (small * scene.render.fps)
            z += speed / (small * scene.render.fps)
    return heights


def _moving_boat(scene, group):
    boat = _boat(group)
    boat.location = (*BOAT["start"], 0)
    boat.realistic_water.makes_ripples = True
    path = []
    for frame in range(1, scene.frame_end + 1):
        t = max(frame - BOAT["leaves"], 0) / scene.render.fps
        path.append(BOAT["start"][0] + BOAT["speed"] * (t * t / 2 if t < 1 else t - 0.5))  # 1 s to full speed
    _keyframe(boat, 0, path)


def _boat(group, length=4.4, stations=24):
    """A small open workboat with a wheelhouse, pointed at both ends.

    A blunt hull would make waves too steep for linear theory, so the waterline is slender.
    """
    def ring(i):
        a = i / stations                                      # 0 stern, 1 bow
        x, full = length * (a - 0.5), max(math.sin(math.pi * a), 0.0)
        water, deck = 0.46 * full ** 1.4 + 0.004, 0.74 * full ** 0.62 + 0.012
        top, keel = 0.42 + 0.30 * max(a - 0.45, 0) ** 2 / 0.3 + 0.10 * (1 - a) ** 2, -0.24 * full ** 0.5 - 0.02
        lean = 0.30 * (a - 0.5) * 2 * abs(a - 0.5) * 2        # stem and stern rake outwards above the water
        half = [(0.004, keel), (0.62 * water, 0.75 * keel), (water, 0.0), (0.55 * water + 0.45 * deck, 0.6 * top),
                (deck, top), (0.88 * deck, top), (0.80 * deck, 0.12 + 0.25 * (1 - full) * top)]
        right = [(x + lean * max(z, 0) / top, y, z) for y, z in half]
        return right + [(px, -y, z) for px, y, z in reversed(right)]
    rings = [ring(i) for i in range(stations + 1)]
    n = len(rings[0])
    faces, paint = [tuple(reversed(range(n))), tuple(range(stations * n, (stations + 1) * n))], [0, 0]
    colour_of = {0: 0, 1: 0, 2: 0, 3: 1, 4: 1, 5: 2, 6: 2, 7: 2, 8: 1, 9: 1, 10: 0, 11: 0, 12: 0, 13: 0}
    for i in range(stations):
        for k in range(n):
            faces.append((i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k))
            paint.append(colour_of[k])
    vertices = [v for r in rings for v in r]

    def block(low, high, slant, colour):
        """Closed box; its top is moved back by slant."""
        first = len(vertices)
        vertices.extend((x + (slant if z == high[2] and x == high[0] else 0), y, z)
                        for z in (low[2], high[2]) for x, y in ((low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1])))
        for face in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            faces.append(tuple(first + f for f in face))
            paint.append(colour)
    block((0.00, -0.42, 0.14), (0.95, 0.42, 0.86), 0.0, 1)        # wheelhouse
    block((0.03, -0.40, 0.87), (0.92, 0.40, 1.20), -0.10, 3)      # windows
    block((-0.12, -0.50, 1.21), (0.98, 0.50, 1.28), 0.0, 1)       # roof
    for x in (0.03, 0.80):                                        # window posts, a little proud of the glass
        for y in (-0.42, 0.38):
            block((x, y, 0.865), (x + 0.06, y + 0.04, 1.205), 0.0, 1)
    block((-1.25, -0.52, 0.30), (-0.95, 0.52, 0.35), 0.0, 2)      # bench
    boat = _mesh_object(group, "Water_Boat", vertices, faces, (0.05, 0.13, 0.30))
    for name, colour, rough in (("Water_Boat_White", (0.80, 0.80, 0.76), 0.5), ("Water_Boat_Wood", (0.36, 0.20, 0.09), 0.7),
                                ("Water_Boat_Glass", (0.02, 0.03, 0.04), 0.08)):
        boat.data.materials.append(_material(name, colour, rough))
    boat.data.polygons.foreach_set("material_index", paint)
    boat.data.shade_smooth()
    boat.data.set_sharp_from_angle(angle=math.radians(35))      # a round hull, crisp edges
    return boat


HEADLANDS = ((-27, 10, 5.2), (25, 8, 4.4), (4, 6, 1.6), (62, 14, 3.4), (-80, 18, 3.4))   # x, half width, height in m


def _shore(group, floor):
    """An uneven bank with sand, then grass, that grows out of the sloping floor behind the water.

    It is fixed to the floor, so the waterline is always where the depth puts it.
    """
    def rise(x, y):
        away = max(y - 31, 0)
        wide = noise.fractal(Vector((x / 38, y / 38, 2.0)), 1.0, 2.0, 4)
        fine = noise.fractal(Vector((x / 5, y / 5, 7.0)), 1.0, 2.0, 4)
        lift = (2.6 * wide + 0.35 * fine) * min(max(y - 12, 0) / 12, 1)                # an irregular waterline
        points = sum(h * math.exp(-((x - at) / w) ** 2) for at, w, h in HEADLANDS)     # with bays between them
        lift += points * (1 + 0.5 * fine) * min(max(y - 2, 0) / 12, 1)
        hill = away * 0.03 + (1.6 + 3.2 * wide) * (1 - math.exp(-(away / 22) ** 2)) + 0.5 * fine * min(away / 10, 1)
        cover = -0.25 + 0.65 * min(max(y - 14, 0) / 10, 1)                              # from here on it hides the bare floor
        return max(lift + hill + cover, 0.04 if y > 22 else -9)
    xs = [-420 + 6 * i for i in range(55)] + [-90 + i for i in range(181)] + [96 + 6 * i for i in range(55)]
    ys = [2 + 0.8 * j for j in range(137)]
    vertices = [(x, y, rise(x, y)) for x in xs for y in ys]
    n = len(ys)
    faces = [(i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1) for i in range(len(xs) - 1) for j in range(n - 1)]
    ground = len(faces)
    _reeds(vertices, faces, rise)
    bank = _mesh_object(group, "Water_Shore", vertices, faces, (0.40, 0.33, 0.22))
    bank.data.shade_smooth()
    bank.data.materials.append(_material("Water_Reeds", (0.115, 0.125, 0.035)))
    bank.data.polygons.foreach_set("material_index", [int(i >= ground) for i in range(len(faces))])
    bank.parent = floor
    tree = _nodes(bank.data.materials[0])

    def add(kind, *inputs, **props):
        node = tree.nodes.new("ShaderNode" + kind)
        for key, value in props.items():
            setattr(node, key, value)
        for socket, value in zip(node.inputs, inputs):
            if isinstance(value, bpy.types.NodeSocket):
                tree.links.new(value, socket)
            elif value is not None:
                socket.default_value = value
        return node

    def blend(factor, a, b):
        node = add("Mix", data_type="RGBA")
        for index, value in ((0, factor), (6, a), (7, b)):
            if isinstance(value, bpy.types.NodeSocket):
                tree.links.new(value, node.inputs[index])
            else:
                node.inputs[index].default_value = (*value, 1)
        return node.outputs[2]
    place = add("NewGeometry").outputs["Position"]
    height = add("SeparateXYZ", place).outputs[2]
    patches = add("TexNoise", place, None, 0.22, 8.0, 0.68).outputs["Fac"]
    grain = add("TexNoise", place, None, 2.6, 8.0, 0.75).outputs["Fac"]
    # The same sand as the floor's, or a hard line shows under water where the bank comes out of the floor.
    speckle = add("TexNoise", place, None, 0.35, 9.0, 0.62).outputs["Fac"]
    sand = blend(add("MapRange", speckle, 0.35, 0.65).outputs[0], (0.33, 0.26, 0.17), (0.52, 0.43, 0.29))
    from_line = add("Math", add("Math", height, 0.12, operation="SUBTRACT").outputs[0], operation="ABSOLUTE").outputs[0]
    sand = blend(add("MapRange", from_line, 0.05, 0.40).outputs[0], (0.17, 0.13, 0.085), sand)    # wet around the waterline
    grass = blend(add("MapRange", grain, 0.36, 0.64).outputs[0], (0.022, 0.042, 0.012), (0.12, 0.155, 0.045))
    wander = add("Math", height, add("Math", patches, 5.0, operation="MULTIPLY").outputs[0], operation="ADD").outputs[0]
    wander = add("Math", wander, add("Math", grain, 1.6, operation="MULTIPLY").outputs[0], operation="ADD").outputs[0]
    cover = add("MapRange", wander, 3.0, 4.0).outputs[0]
    shader = tree.nodes["Principled BSDF"]
    tree.links.new(blend(cover, sand, grass), shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.95
    bump = add("Bump", 0.9, 0.35)
    tree.links.new(grain, bump.inputs["Height"])
    tree.links.new(bump.outputs[0], shader.inputs["Normal"])
    return bank


def _reeds(vertices, faces, rise):
    """Clumps of upright blades along the waterline of a lake 6 m deep, the depth of the lake presets."""
    random = Random(3)
    slope = math.radians(FLOOR_SLOPE)
    for _ in range(260):
        middle = random.uniform(-110, 110)
        if noise.noise(Vector((middle / 16, 4.0, 1.0))) < -0.05:   # gaps, so the shore stays visible
            continue
        # The waterline: where floor and bank together reach the still level.
        shore = next((y / 4 for y in range(20, 180) if y / 4 * math.sin(slope) + rise(middle, y / 4) * math.cos(slope) > 6.0), 29)
        wide, tall = random.uniform(0.5, 1.8), random.uniform(0.8, 1.7)
        for _ in range(int(75 * wide)):
            x, y = random.gauss(middle, wide), random.gauss(shore - 1.0, 1.0)
            high, lean, turn = tall * random.uniform(0.6, 1.1), random.gauss(0, 0.16), random.uniform(0, math.pi)
            z, half, first = rise(x, y) - 0.1, 0.022, len(vertices)
            across = half * math.cos(turn), half * math.sin(turn)
            vertices.extend(((x - across[0], y - across[1], z), (x + across[0], y + across[1], z),
                             (x + lean * high, y + high * math.sin(slope), z + high * math.cos(slope))))   # upright in the world
            faces.append((first, first + 1, first + 2))


def _sand(material, light, dark):
    """Sand in soft patches of a few metres with finer mottling."""
    tree = _nodes(material)
    place = tree.nodes.new("ShaderNodeTexCoord")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 0.35, 9.0
    noise.inputs["Roughness"].default_value = 0.62
    spread = tree.nodes.new("ShaderNodeMapRange")
    spread.inputs["From Min"].default_value, spread.inputs["From Max"].default_value = 0.35, 0.65
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value, mix.inputs[7].default_value = (*dark, 1), (*light, 1)
    tree.links.new(place.outputs["Object"], noise.inputs["Vector"])
    tree.links.new(noise.outputs[0], spread.inputs["Value"])
    tree.links.new(spread.outputs[0], mix.inputs[0])
    tree.links.new(mix.outputs[2], tree.nodes["Principled BSDF"].inputs["Base Color"])


def _marker(group, name, role, location):
    marker = bpy.data.objects.new(name, None)
    marker[surface.ROLE] = role
    marker.empty_display_size = 0.5
    marker.location = location
    group.objects.link(marker)


def _daylight(scene, group):
    sun = bpy.data.objects.new("Water_Sun", bpy.data.lights.new("Water_Sun", "SUN"))
    sun.data.angle = math.radians(0.53)
    group.objects.link(sun)
    scene.world = bpy.data.worlds.new("Water_Sky")
    _sky_nodes(scene.world)


def _sky_nodes(world):
    """Blender's own sky model, with simple clouds.

    Below the horizon lies distant water: the horizon's colour, dimmed as by reflection at a low angle.
    Without it the end of the water sheet shows as a pale band.
    """
    if world.node_tree is None:
        world.use_nodes = True
    tree = world.node_tree

    def add(kind, *inputs, name="", **props):
        node = tree.nodes.new("ShaderNode" + kind)
        for key, value in props.items():
            setattr(node, key, value)
        node.name = name or node.name
        for socket, value in zip(node.inputs, inputs):
            if isinstance(value, bpy.types.NodeSocket):
                tree.links.new(value, socket)
            elif value is not None:
                socket.default_value = value
        return node

    parts = add("SeparateXYZ", add("TexCoord").outputs["Generated"])
    up = add("Math", parts.outputs[2], 0.015, operation="MAXIMUM").outputs[0]
    ahead = add("CombineXYZ", parts.outputs[0], parts.outputs[1], up).outputs[0]
    sky = add("TexSky", ahead, name="sky", sky_type="MULTIPLE_SCATTERING", sun_disc=False)
    blue = add("VectorMath", sky.outputs[0], name="sky_strength", operation="SCALE").outputs[0]
    # Clouds lie on a flat ceiling, so they shrink towards the horizon.
    flat = add("Math", up, 0.12, operation="ADD").outputs[0]
    ceiling = add("CombineXYZ", add("Math", parts.outputs[0], flat, operation="DIVIDE").outputs[0],
                  add("Math", parts.outputs[1], flat, operation="DIVIDE").outputs[0], 3.7).outputs[0]
    noise = add("TexNoise", ceiling, None, 0.9, 7.0, 0.55).outputs["Fac"]
    cover = add("MapRange", noise, 0.5, 0.7, 0.0, 1.0, name="cloud_cover", interpolation_type="SMOOTHSTEP").outputs[0]
    shade = add("TexNoise", ceiling, None, 1.6, 5.0, 0.5).outputs["Fac"]
    grey = add("MapRange", shade, 0.3, 0.7, 0.75, 1.15, name="cloud_shade").outputs[0]
    # Towards the horizon clouds melt into an even haze; there the pattern would be stretched into streaks.
    high = add("MapRange", parts.outputs[2], 0.02, 0.16, 0.0, 1.0, interpolation_type="SMOOTHSTEP").outputs[0]
    haze = add("Value", name="horizon_cloud").outputs[0]
    grey = add("MapRange", high, 0.0, 1.0, 0.85, grey).outputs[0]
    cover = add("MapRange", high, 0.0, 1.0, haze, cover).outputs[0]
    cloud = add("VectorMath", (1, 1, 1), name="cloud_colour", operation="SCALE")
    tree.links.new(grey, cloud.inputs["Scale"])
    mix = add("Mix", cover, data_type="RGBA")
    tree.links.new(blue, mix.inputs[6])
    tree.links.new(cloud.outputs[0], mix.inputs[7])
    below = add("MapRange", parts.outputs[2], -0.002, 0.0, 0.5, 1.0, name="distant_water").outputs[0]
    seen = add("VectorMath", mix.outputs[2], operation="SCALE")
    tree.links.new(below, seen.inputs["Scale"])
    tree.links.new(seen.outputs[0], tree.nodes["Background"].inputs["Color"])


# ------------------------------------------------------------ one view per preset

LAKE_SKY = {"height": 32, "heading": 52, "sun": 3.5, "clouds": (0.50, 0.72), "cloud": (0.95, 0.97, 1.0),
            "shade": (0.75, 1.15), "haze": 0.12}
SKIES = {
    "clear": LAKE_SKY,
    "evening": {**LAKE_SKY, "height": 21, "heading": 62, "sun": 3.0, "clouds": (0.52, 0.75), "cloud": (0.95, 0.82, 0.70)},
    "sea": {**LAKE_SKY, "height": 34, "heading": 48, "sun": 3.4, "clouds": (0.50, 0.72), "cloud": (0.62, 0.70, 0.78), "haze": 0.90},
    "ocean": {**LAKE_SKY, "height": 28, "heading": 330, "sun": 3.4, "cloud": (0.62, 0.70, 0.78), "haze": 0.90},
    "noon": {**LAKE_SKY, "height": 62, "sun": 3.8},
    "ahead": {**LAKE_SKY, "height": 24, "heading": 105, "sun": 3.0},      # low sun in front of a camera looking along +X
    "behind": {**LAKE_SKY, "height": 30, "heading": 150, "sun": 3.5},     # sun behind a splash seen along +Y
    "storm": {"height": 30, "heading": 120, "sun": 0.35, "clouds": (0.10, 0.36), "cloud": (0.40, 0.45, 0.51),
              "shade": (0.35, 1.35), "haze": 1.0},
    "storm_sea": {"height": 34, "heading": 40, "sun": 1.8, "clouds": (0.25, 0.60), "cloud": (0.36, 0.40, 0.45),
                  "shade": (0.40, 1.35), "haze": 0.95},
}
LAKE = ("Water_Floor", "Water_Shore")
LAKE_OBJECTS = LAKE + ("Water_Post", "Water_Block")
# shown objects, sky, camera place, looks at, lens in mm, frame that shows it best, settings of the extent
_WIDE = {"shared.surface_size": 90.0, "shared.distant_size": 1600.0}
_NEAR = {"shared.surface_size": 60.0, "shared.distant_size": 1600.0, "ripples.area_size": 40.0, "liquid.area_size": 5.0, "liquid.area_x": 0.7,
         "liquid.area_y": -4.0, "liquid.duration": 4.0, "ripples.smallest_ripple": 0.5}
# Fine cells, or the short waves are missing and the sea looks like rolling land.
_SEA = {"shared.surface_size": 320.0, "shared.distant_size": 12000.0, "shared.final_resolution": 1280}
_LAND = {"shared.final_resolution": 640}
VIEWS = {
    "still_water": (LAKE_OBJECTS + ("Water_Ball", "Water_Boat", "Water_Pipe"), "clear",
                    (0, -27, 7), (0, 0, 0.8), 32, 100, _NEAR),
    "calm_lake": (LAKE, "evening", (-24, 0, 4.5), (12.0, 24, 1.2), 30, 60, _WIDE),
    "breezy_lake": (LAKE, "clear", (24, -8, 3.5), (-14.0, 22, 0.8), 32, 60, _WIDE),
    "coastal_sea": (LAKE_OBJECTS, "sea", (-3, -40, 5.0), (0.5, 5, 1.0), 32, 60, {"shared.surface_size": 120.0, "shared.distant_size": 4000.0}),
    "open_ocean": ((), "ocean", (60, -130, 8.0), (0, 0, 0.5), 38, 60, _SEA),
    "stormy_coast": (LAKE_OBJECTS, "storm", (-3, -40, 7.0), (0.5, 5, 1.0), 32, 60, {"shared.surface_size": 160.0, "shared.distant_size": 4000.0}),
    "stormy_ocean": ((), "storm_sea", (130, 30, 9.0), (0, -30, 4.0), 40, 60, _SEA),
    # No shore here: splash and lake then mirror the same sky.
    "object_drop": (("Water_Ball",), "behind", (-1.6, -8.6, 1.25), (0.0, -4.0, 0.35), 38, 31,
                    {**_NEAR, "liquid.area_size": 4.0, "liquid.area_x": 0.0}),
    "object_wake": (("Water_Floor", "Water_Shore", "Water_Boat"), "ahead", (-7.5, -18.0, 6.5), (0.6, -10.3, 0.0), 32, 222, _NEAR),
    "pour_pool": (("Water_Pool", "Water_Pipe"), "noon", (-1.3, -2.7, 1.0), (-1.45, 0.0, 0.22), 35, 40, {
        **_NEAR, "shared.surface_size": 6.0, "shared.distant_size": 0.0, "ripples.area_size": 6.0, "ripples.smallest_ripple": 0.2,
        "liquid.area_size": 2.0, "liquid.area_x": -1.4, "liquid.area_y": 0.0}),
}
HAZE = {"stormy_ocean": 700.0, "open_ocean": 2600.0}   # m, distance at which contrast is 37 %
MOVABLE = ("Water_Floor", "Water_Shore", "Water_Post", "Water_Block", "Water_Ball", "Water_Boat", "Water_Pipe", "Water_Pool")
MARK = "realistic_water_test_scene"


def arrange(scene, name):
    """Set up objects, sky and camera of the test scene for a preset. Returns the settings of its extent.

    Any other scene is left alone. Objects are found by their role in the test scene, not by name.
    """
    if not scene.get(MARK) or name not in VIEWS:
        return {}
    shown, sky, place, target, lens, best, extent = VIEWS[name]
    here = {o.get(MARK): o for o in scene.objects if o.get(MARK)}
    for part in MOVABLE:
        obj = here.get(part)
        if obj is None:
            continue
        obj.hide_render = obj.hide_viewport = part not in shown
        water = obj.realistic_water
        water.makes_ripples = part in shown and part in ("Water_Ball", "Water_Boat")
        water.splashes = part in shown and part == "Water_Ball"
        water.reflects_ripples = part in shown and part in ("Water_Post", "Water_Block")
    spout = (-2.15, 0.0) if name == "pour_pool" else (2.0, -4.0)
    point = surface.by_role(scene, "spout_point")
    if point:
        point.location = (*spout, 0.8 if name == "pour_pool" else 1.3)
    if "Water_Pipe" in here:
        # The end of the pipe lies 3 cm before the pouring point, against the stream.
        tilt = math.radians(settings.PRESETS[name][1]["liquid.pour_tilt"])
        here["Water_Pipe"].location = (spout[0], spout[1], 0.77 if name == "pour_pool" else 1.27)
        here["Water_Pipe"].rotation_euler = (0, -tilt, 0)
        if tilt:
            here["Water_Pipe"].location = (spout[0] - 0.02 * math.sin(tilt), spout[1], 0.8 + 0.02 * math.cos(tilt))
        wide = settings.BY_KEY["liquid.opening_size"].default
        thin = settings.PRESETS[name][1]["liquid.opening_size"] / wide      # the pipe fits the preset's opening
        here["Water_Pipe"].scale = (thin, thin, 1)
    if "Water_Camera" in here:
        camera = here["Water_Camera"]
        dx, dy, dz = (b - a for a, b in zip(place, target))
        camera.location, camera.data.lens = place, lens
        camera.data.clip_end = 12000
        camera.rotation_euler = (math.pi / 2 + math.atan2(dz, math.hypot(dx, dy)), 0, math.atan2(-dx, dy))
    if "Water_Sun" in here and scene.world and "sky" in scene.world.node_tree.nodes:
        _set_sky(here["Water_Sun"], scene.world.node_tree.nodes, SKIES[sky])
    _set_haze(scene, HAZE.get(name), SKIES[sky]["cloud"])
    if scene.world and "distant_water" in scene.world.node_tree.nodes:   # hazy water ends in the colour of the sky
        scene.world.node_tree.nodes["distant_water"].inputs["To Min"].default_value = 1.0 if name in HAZE else 0.5
    scene["best_frame"] = best
    return {**_LAND, **extent}


def _set_haze(scene, length, cloud):
    """Air between camera and far waves: contrast falls as exp(-distance / length). ARTISTIC, part of the picture only."""
    old = scene.compositing_node_group
    scene.compositing_node_group = None
    if old and old.get(MARK):
        bpy.data.node_groups.remove(old)
    if not length:
        return
    scene.view_layers[0].use_pass_z = True
    tree = bpy.data.node_groups.new("Water_Haze", "CompositorNodeTree")
    tree[MARK] = True
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    source, out = tree.nodes.new("CompositorNodeRLayers"), tree.nodes.new("NodeGroupOutput")
    source.scene = scene

    def calculate(operation, a, b):
        node = tree.nodes.new("ShaderNodeMath")
        node.operation = operation
        for socket, value in zip(node.inputs, (a, b)):
            if isinstance(value, bpy.types.NodeSocket):
                tree.links.new(value, socket)
            else:
                socket.default_value = value
        return node.outputs[0]

    depth = source.outputs["Depth"]
    veil = calculate("SUBTRACT", 1.0, calculate("EXPONENT", calculate("DIVIDE", depth, -length), 0.0))
    veil = calculate("MULTIPLY", veil, calculate("LESS_THAN", depth, 11000.0))      # the sky has its own haze
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    tree.links.new(veil, mix.inputs[0])
    tree.links.new(source.outputs["Image"], mix.inputs[6])
    mix.inputs[7].default_value = (*(0.85 * c for c in cloud), 1)                   # the sky's colour at the horizon
    tree.links.new(mix.outputs[2], out.inputs[0])
    scene.compositing_node_group = tree


def _set_sky(sun, nodes, look):
    height, heading = math.radians(look["height"]), math.radians(look["heading"])
    sun.rotation_euler = (math.pi / 2 - height, 0, heading)
    sun.data.energy, sun.data.color = look["sun"], (1.0, 0.95, 0.88) if look["height"] > 20 else (1.0, 0.80, 0.60)
    # The lamp shines along its -Z axis; the sky counts its angle clockwise from +Y.
    sky = nodes["sky"]
    sky.sun_elevation, sky.sun_rotation = height, math.pi - heading
    nodes["sky_strength"].inputs["Scale"].default_value = 0.11
    nodes["cloud_cover"].inputs["From Min"].default_value, nodes["cloud_cover"].inputs["From Max"].default_value = look["clouds"]
    nodes["cloud_colour"].inputs[0].default_value = look["cloud"]
    nodes["horizon_cloud"].outputs[0].default_value = look["haze"]
    nodes["cloud_shade"].inputs["To Min"].default_value, nodes["cloud_shade"].inputs["To Max"].default_value = look["shade"]


def _garden_wall(vertices, faces, ground):
    """A plain wall 2 m high, 7 m behind the pool and beside it."""
    for x0, y0, x1, y1 in ((-14, 10, 14, 10.3), (-10.3, -14, -10, 10), (10, -14, 10.3, 10)):
        first = len(vertices)
        vertices += [(x, y, z) for z in (ground - 0.1, ground + 2.0) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        faces += [(first + 4, first + 5, first + 6, first + 7)]
        faces += [(first + i, first + (i + 1) % 4, first + 4 + (i + 1) % 4, first + 4 + i) for i in range(4)]


def _pool(group):
    """An open basin, 6 x 6 m inside and 1.5 m deep, with tiles of 25 cm."""
    x, wall, rim, bottom = 3.0, 0.3, 0.22, -1.5
    outer, deck = x + wall, 40.0
    rings = [(outer, bottom - wall), (outer, rim), (x, rim), (x, bottom)]
    vertices = [(sx * r, sy * r, z) for r, z in rings for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    faces = [(3, 2, 1, 0), (12, 13, 14, 15)]
    faces += [(a * 4 + i, a * 4 + (i + 1) % 4, a * 4 + 4 + (i + 1) % 4, a * 4 + 4 + i) for a in range(3) for i in range(4)]
    # Paving around it, 10 cm below the rim, out to a hedge that closes the view.
    first = len(vertices)
    for r, z in ((outer, rim - 0.1), (deck, rim - 0.1)):
        vertices += [(sx * r, sy * r, z) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    paved = len(faces)
    faces += [(first + i, first + 4 + i, first + 4 + (i + 1) % 4, first + (i + 1) % 4) for i in range(4)]
    hedge = len(faces)
    _garden_wall(vertices, faces, rim - 0.1)
    pool = _mesh_object(group, "Water_Pool", vertices, faces, (0.75, 0.80, 0.80))
    pool.data.materials.append(_material("Water_Paving", (0.44, 0.45, 0.45)))
    _sand(pool.data.materials[1], (0.48, 0.49, 0.49), (0.36, 0.37, 0.37))
    pool.data.materials.append(_material("Water_Garden_Wall", (0.60, 0.62, 0.63)))
    _sand(pool.data.materials[2], (0.62, 0.64, 0.65), (0.54, 0.56, 0.57))
    pool.data.polygons.foreach_set("material_index", [0 if i < paved else 1 if i < hedge else 2 for i in range(len(faces))])
    tree = _nodes(pool.data.materials[0])
    place = tree.nodes.new("ShaderNodeTexCoord")
    parts = tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(place.outputs["Object"], parts.inputs[0])
    lines = None
    for axis in range(3):   # a joint wherever one coordinate is near a multiple of 25 cm; faces lie half a tile off
        near = tree.nodes.new("ShaderNodeMath")
        near.operation, near.inputs[1].default_value = "PINGPONG", 0.125
        shift = tree.nodes.new("ShaderNodeMath")
        shift.operation, shift.inputs[1].default_value = "ADD", 0.06
        tree.links.new(parts.outputs[axis], shift.inputs[0])
        tree.links.new(shift.outputs[0], near.inputs[0])
        joint = tree.nodes.new("ShaderNodeMath")
        joint.operation, joint.inputs[1].default_value = "LESS_THAN", 0.005
        tree.links.new(near.outputs[0], joint.inputs[0])
        if lines is None:
            lines = joint.outputs[0]
        else:
            both = tree.nodes.new("ShaderNodeMath")
            both.operation = "MAXIMUM"
            tree.links.new(lines, both.inputs[0])
            tree.links.new(joint.outputs[0], both.inputs[1])
            lines = both.outputs[0]
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value, mix.inputs[7].default_value = (0.20, 0.44, 0.51, 1), (0.48, 0.60, 0.63, 1)
    tree.links.new(lines, mix.inputs[0])
    tree.links.new(mix.outputs[2], tree.nodes["Principled BSDF"].inputs["Base Color"])
    tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.35
    return pool
