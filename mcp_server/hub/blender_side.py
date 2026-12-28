"""Actions inside Blender that every plugin shares: list objects, render, save."""
import time

import bpy
from mathutils import Vector


class NotPossible(Exception):
    pass


USER_ERRORS = (NotPossible,)


def objects(ctx):
    scene = bpy.context.scene
    return {"scene": scene.name, "frames": [scene.frame_start, scene.frame_end], "fps": scene.render.fps / scene.render.fps_base,
            "objects": [{"name": o.name, "type": o.type, "location": [round(v, 3) for v in o.matrix_world.translation],
                         "animated": o.animation_data is not None} for o in scene.objects]}


def viewpoint(scene, camera_at, look_at):
    """A camera of its own for one picture. Lens and depth range come from the scene's camera, if there is one."""
    way = Vector(look_at) - Vector(camera_at)
    if way.length < 0.01:
        raise NotPossible("camera_at and look_at must be at least 1 cm apart.")
    data = scene.camera.data.copy() if scene.camera and scene.camera.type == "CAMERA" else bpy.data.cameras.new("Preview")
    data.type, data.dof.use_dof, data.shift_x, data.shift_y = "PERSP", False, 0, 0
    camera = bpy.data.objects.new("Preview", data)
    camera.location, camera.rotation_euler = camera_at, way.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera


def render(ctx, frame, percent, samples, camera_at, look_at):
    """Render one picture on the processor. The project itself is not changed."""
    scene = bpy.context.scene
    if camera_at:
        viewpoint(scene, camera_at, look_at)
    if scene.camera is None:
        raise NotPossible("The scene has no camera. Give camera_at and look_at, or use a file with a camera.")
    frame = int(scene.get("best_frame", scene.frame_current)) if frame is None else frame
    began = time.time()
    scene.frame_set(frame)
    ready = time.time()
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.render.resolution_percentage = percent
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(ctx.folder / "image.png")
    bpy.ops.render.render(write_still=True)
    size = [scene.render.resolution_x * percent // 100, scene.render.resolution_y * percent // 100]
    return {"frame": frame, "size": size, "samples": samples, "prepare_seconds": round(ready - began, 1),
            "render_seconds": round(time.time() - ready, 1), "notes": ctx.notes(scene)}


def save(ctx, path):
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, compress=True, check_existing=False)
    return {"notes": ctx.notes(bpy.context.scene)}


ACTIONS = {"objects": objects, "render": render, "save": save}
