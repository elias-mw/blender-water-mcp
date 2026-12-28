"""The "Water" tab in the 3D view sidebar. All work goes through api.py."""
import bpy

from . import api, settings, surface

# Parameters that only matter for some choices: key -> (other key, value)
SHOW_ONLY_IF = {
    "waves.spreading_exponent": ("waves.spreading_model", "FIXED"),
    "waves.loop_duration": ("waves.looping", True),
    "waves.single_wavelength": ("waves.spectrum", "SINGLE"),
    "waves.single_height": ("waves.spectrum", "SINGLE"),
    "ripples.edge_width": ("ripples.reflect_edges", False),
    "liquid.flip_ratio": ("liquid.method", "FLIP"),
    "liquid.ripple_pull": ("liquid.makes_ripples", True),
    **{f"liquid.{name}": ("liquid.pour", True) for name in
       ("flow_rate", "opening_size", "pour_tilt", "pour_heading", "pour_start", "pour_stop")},
}
WIND_SEA_ONLY = {"waves.wind_speed", "waves.fetch", "waves.peak_enhancement", "waves.spreading_model",
                 "waves.spreading_exponent", "waves.seed", "waves.tile_size"}


class WATER_OT_create_surface(bpy.types.Operator):
    """Add a water surface to this scene"""
    bl_idname = "realistic_water.create_surface"
    bl_label = "Add water surface"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        api.create_surface(context.scene)
        return {"FINISHED"}


class WATER_OT_create_test_scene(bpy.types.Operator):
    """Make a new scene with water, a sloping floor, two objects and daylight. Your current scene is kept"""
    bl_idname = "realistic_water.create_test_scene"
    bl_label = "New test scene"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        self.report({"INFO"}, f"Created scene '{api.create_test_scene()['scene']}'")
        return {"FINISHED"}


class WATER_OT_apply_preset(bpy.types.Operator):
    """Set all water settings for this kind of water. Presets with liquid need Simulate liquid afterwards"""
    bl_idname = "realistic_water.apply_preset"
    bl_label = "Apply water preset"
    bl_options = {"REGISTER", "UNDO"}

    preset: bpy.props.EnumProperty(items=[(k, v[0], "") for k, v in settings.PRESETS.items()])

    def execute(self, context):
        api.apply_preset(self.preset, context.scene)
        return {"FINISHED"}


class WATER_OT_recalculate_ripples(bpy.types.Operator):
    """Read the motion of all water objects again and recalculate their ripples"""
    bl_idname = "realistic_water.recalculate_ripples"
    bl_label = "Recalculate ripples"

    def execute(self, context):
        api.recalculate_ripples(context.scene)
        return {"FINISHED"}


class WATER_OT_place_spout(bpy.types.Operator):
    """Put the pouring point at the 3D cursor"""
    bl_idname = "realistic_water.place_spout"
    bl_label = "Pouring point to 3D cursor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        api.place_spout(tuple(context.scene.cursor.location), context.scene)
        return {"FINISHED"}


class WATER_OT_simulate_liquid(bpy.types.Operator):
    """Simulate pouring and splashing. Blender does not respond until it is finished"""
    bl_idname = "realistic_water.simulate_liquid"
    bl_label = "Simulate liquid"

    def execute(self, context):
        try:
            info = api.simulate_liquid(context.scene)
        except (api.LiquidError, api.SettingsError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{info['frames']} frames in {info['seconds']:.0f} s, {info['megabytes']:.0f} MB")
        return {"FINISHED"}


class WATER_OT_clear_liquid_cache(bpy.types.Operator):
    """Delete the liquid simulations made by this plugin beside this file. No other files are touched"""
    bl_idname = "realistic_water.clear_liquid_cache"
    bl_label = "Clear liquid cache"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        self.report({"INFO"}, f"{api.clear_liquid_cache(context.scene):.0f} MB deleted")
        return {"FINISHED"}


class WATER_PT_main(bpy.types.Panel):
    bl_idname = "WATER_PT_main"
    bl_label = "Realistic Water"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Water"

    def draw(self, context):
        layout = self.layout
        if surface.find(context.scene) is None:
            layout.operator("realistic_water.create_surface", icon="MOD_OCEAN")
            layout.operator("realistic_water.create_test_scene", icon="SCENE_DATA")
            return
        layout.operator_menu_enum("realistic_water.apply_preset", "preset", text="Presets", icon="PRESET")
        layout.prop(settings.root(context.scene).shared, "quality", expand=True)
        column = layout.column(align=True)
        column.scale_y = 0.8
        w = surface.wave_input(context.scene)
        if settings.root(context.scene).waves.enabled:
            column.label(text=f"Expected wave height: {_expected(w):.2f} m")
            for note in surface.waves.validity_warnings(w):
                column.label(text=note, icon="INFO")


_cache = {}


def _expected(w):
    """The panel redraws often; the integral changes only with the settings."""
    if w not in _cache:
        _cache.clear()
        _cache[w] = surface.waves.expected_height(w)
    return _cache[w]


def _draw_group(self, context):
    scene, group = context.scene, self.group
    layout = self.layout.column()   # full-width fields, so names keep their unit and star
    single = settings.read(scene, "waves.spectrum") == "SINGLE"
    keys = settings.GROUPS[group][1]
    for key in keys:
        if single and key in WIND_SEA_ONLY:
            continue
        condition = SHOW_ONLY_IF.get(key)
        if condition and settings.read(scene, condition[0]) != condition[1]:
            continue
        part, name = key.split(".")
        if settings.BY_KEY[key].kind == "enum":   # a menu does not show its own name
            layout.label(text=settings.BY_KEY[key].label + ":")
            layout.prop(getattr(settings.root(scene), part), name, text="")
        else:
            layout.prop(getattr(settings.root(scene), part), name)
    if any(settings.BY_KEY[key].source == "artistic" for key in keys):
        layout.label(text="* artistic control, not a measured value")
    if group == "pouring":
        layout.operator("realistic_water.place_spout", icon="CURSOR")
    if group == "splashes":
        layout.operator("realistic_water.simulate_liquid", icon="MOD_FLUIDSIM")
        layout.operator("realistic_water.clear_liquid_cache", icon="TRASH")
        column = layout.column(align=True)
        for note in api.liquid_info(scene)["warnings"]:
            column.label(text=note, icon="INFO")


def _group_panel(group, label):
    return type(f"WATER_PT_{group}", (bpy.types.Panel,), {
        "bl_idname": f"WATER_PT_{group}", "bl_label": label, "bl_parent_id": "WATER_PT_main",
        "bl_space_type": "VIEW_3D", "bl_region_type": "UI", "bl_category": "Water",
        "bl_options": set() if group in OPEN_AT_FIRST else {"DEFAULT_CLOSED"},
        "group": group, "draw": _draw_group,
        "poll": classmethod(lambda cls, context: surface.find(context.scene) is not None)})


class WATER_PT_objects(bpy.types.Panel):
    bl_idname = "WATER_PT_objects"
    bl_label = "Water objects"
    bl_parent_id = "WATER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Water"

    @classmethod
    def poll(cls, context):
        return surface.find(context.scene) is not None

    def draw(self, context):
        layout = self.layout
        obj = context.object
        if obj and obj.type == "MESH" and obj.get(surface.ROLE) not in ("surface", "distance", "floor", "liquid"):
            layout.label(text=obj.name, icon="OBJECT_DATA")
            layout.prop(obj.realistic_water, "makes_ripples")
            layout.prop(obj.realistic_water, "reflects_ripples")
            layout.prop(obj.realistic_water, "strength")
            layout.prop(obj.realistic_water, "splashes")
        else:
            layout.label(text="Select a mesh object to choose it", icon="INFO")
        for entry in api.list_water_objects(context.scene):
            does = [text for key, text in (("makes_ripples", "makes"), ("reflects_ripples", "reflects")) if entry[key]]
            layout.label(text=f"{entry['name']}: {' and '.join(does)} ripples", icon="DOT")
        layout.operator("realistic_water.recalculate_ripples", icon="FILE_REFRESH")


OPEN_AT_FIRST = {"wind", "colour", "foam"}
CLASSES = [WATER_OT_create_surface, WATER_OT_create_test_scene, WATER_OT_apply_preset, WATER_OT_recalculate_ripples,
           WATER_OT_place_spout, WATER_OT_simulate_liquid, WATER_OT_clear_liquid_cache, WATER_PT_main]
CLASSES += [_group_panel(group, label) for group, (label, _) in settings.GROUPS.items()]
CLASSES.append(WATER_PT_objects)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
