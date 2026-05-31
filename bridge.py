"""
bridge.py — MCP bridge for the official Blender Lab addon (Blender 5.1+)

Translates between two protocols:

  MCP client (Claude Code, etc.)
       <── JSON-RPC 2.0 / stdio ──>
  THIS SCRIPT
       <── null-byte-delimited JSON / TCP ──>
  Blender Lab MCP addon (localhost:9876)

Quick start
-----------
1. In Blender 5.1+: Extensions > Get Extensions > search "MCP" > install
   the official Blender Lab MCP addon, then enable it and click
   "Start MCP Server" in the addon preferences.

2. Register with Claude Code (one-time):
     claude mcp add blender python /path/to/bridge.py

3. Start using Blender tools from Claude Code.

Dependencies: mcp >= 1.0  (pip install mcp)

Protocol note
-------------
The official Blender Lab addon uses a null-byte-delimited TCP JSON protocol,
NOT the WebSocket protocol used by community addons. If you see:

    Incomplete JSON response received

you are running uvx blender-mcp (the community package) against the
official Blender Lab addon. Use this bridge instead.

License: MIT
"""

import asyncio
import json
import os
import socket

import mcp.server.stdio
from mcp.server import Server
from mcp.types import TextContent, Tool

BLENDER_HOST: str = os.environ.get("BLENDER_HOST", "127.0.0.1")
BLENDER_PORT: int = int(os.environ.get("BLENDER_PORT", "9876"))
SOCKET_TIMEOUT: float = float(os.environ.get("BLENDER_TIMEOUT", "30"))


# ---------------------------------------------------------------------------
# Blender TCP client — null-byte-delimited JSON

def blender_exec(code: str, strict_json: bool = False) -> dict:
    """Send one execute request to Blender and return the response dict."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(SOCKET_TIMEOUT)
    try:
        s.connect((BLENDER_HOST, BLENDER_PORT))
        payload = json.dumps({"type": "execute", "code": code, "strict_json": strict_json}) + "\0"
        s.sendall(payload.encode("utf-8"))
        buf = bytearray()
        while b"\0" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf.extend(chunk)
        null_idx = buf.index(b"\0") if b"\0" in buf else len(buf)
        return json.loads(buf[:null_idx])
    except ConnectionRefusedError:
        return {
            "status": "error",
            "message": (
                f"Could not connect to Blender at {BLENDER_HOST}:{BLENDER_PORT}. "
                "Make sure Blender is open and the MCP addon server is started."
            ),
        }
    finally:
        s.close()


def _fmt(resp: dict) -> str:
    lines = []
    if resp.get("status") == "error":
        lines.append(f"ERROR: {resp.get('message', 'unknown error')}")
    else:
        result = resp.get("result", {})
        lines.append(json.dumps(result, indent=2) if result else "OK")
    for key in ("stdout", "stderr"):
        if resp.get(key):
            lines.append(f"\n--- {key} ---\n{resp[key]}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# MCP server

server = Server("blender-lab-mcp")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="blender_execute",
            description=(
                "Execute arbitrary Python inside Blender. "
                "Assign return values to the `result` dict. "
                "Example: result = {'version': bpy.app.version_string}"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Python code to run."},
                },
                "required": ["code"],
            },
        ),
        Tool(
            name="blender_get_scene",
            description="Return objects, render settings, and frame range for the current scene.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="blender_clear_scene",
            description="Delete all mesh objects, lights, and cameras to start fresh.",
            inputSchema={
                "type": "object",
                "properties": {
                    "keep_world": {"type": "boolean", "description": "Preserve world/background settings (default: true)"},
                },
            },
        ),
        Tool(
            name="blender_create_object",
            description="Add a mesh primitive (CUBE, SPHERE, CYLINDER, CONE, TORUS, PLANE, EMPTY).",
            inputSchema={
                "type": "object",
                "properties": {
                    "primitive": {"type": "string", "enum": ["CUBE", "SPHERE", "CYLINDER", "CONE", "TORUS", "PLANE", "EMPTY"]},
                    "name": {"type": "string"},
                    "location": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z]"},
                    "scale": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z]"},
                    "segments": {"type": "integer", "description": "Sphere/cylinder segment count"},
                },
                "required": ["primitive"],
            },
        ),
        Tool(
            name="blender_add_light",
            description="Add a light (SUN, POINT, SPOT, AREA) with position, energy, and color.",
            inputSchema={
                "type": "object",
                "properties": {
                    "light_type": {"type": "string", "enum": ["SUN", "POINT", "SPOT", "AREA"]},
                    "name": {"type": "string"},
                    "location": {"type": "array", "items": {"type": "number"}},
                    "energy": {"type": "number"},
                    "color": {"type": "array", "items": {"type": "number"}, "description": "[R, G, B]"},
                    "radius": {"type": "number"},
                },
                "required": ["light_type"],
            },
        ),
        Tool(
            name="blender_set_camera",
            description="Position the active camera and aim it at a target point.",
            inputSchema={
                "type": "object",
                "properties": {
                    "location": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z]"},
                    "look_at": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] target"},
                    "lens": {"type": "number", "description": "Focal length in mm"},
                    "name": {"type": "string"},
                },
                "required": ["location", "look_at"],
            },
        ),
        Tool(
            name="blender_set_material",
            description="Create/assign a Principled BSDF material with color, emission, alpha, roughness.",
            inputSchema={
                "type": "object",
                "properties": {
                    "object_name": {"type": "string"},
                    "material_name": {"type": "string"},
                    "color": {"type": "array", "items": {"type": "number"}, "description": "[R, G, B] or [R, G, B, A]"},
                    "emission_strength": {"type": "number"},
                    "alpha": {"type": "number", "description": "0–1 opacity"},
                    "roughness": {"type": "number"},
                    "metallic": {"type": "number"},
                },
                "required": ["object_name", "material_name", "color"],
            },
        ),
        Tool(
            name="blender_set_keyframe",
            description="Insert location / rotation / scale keyframes on an object at a given frame.",
            inputSchema={
                "type": "object",
                "properties": {
                    "object_name": {"type": "string"},
                    "frame": {"type": "integer"},
                    "location": {"type": "array", "items": {"type": "number"}},
                    "rotation_euler": {"type": "array", "items": {"type": "number"}, "description": "radians"},
                    "scale": {"type": "array", "items": {"type": "number"}},
                },
                "required": ["object_name", "frame"],
            },
        ),
        Tool(
            name="blender_set_render_settings",
            description="Configure render engine, resolution, FPS, frame range, samples, and output.",
            inputSchema={
                "type": "object",
                "properties": {
                    "engine": {"type": "string", "enum": ["BLENDER_EEVEE_NEXT", "CYCLES", "BLENDER_WORKBENCH"]},
                    "resolution_x": {"type": "integer"},
                    "resolution_y": {"type": "integer"},
                    "fps": {"type": "integer"},
                    "frame_start": {"type": "integer"},
                    "frame_end": {"type": "integer"},
                    "samples": {"type": "integer"},
                    "output_path": {"type": "string"},
                    "output_format": {"type": "string", "enum": ["PNG", "JPEG", "OPEN_EXR", "FFMPEG"]},
                },
            },
        ),
        Tool(
            name="blender_render_frame",
            description="Render the scene at a specific frame and save to a file.",
            inputSchema={
                "type": "object",
                "properties": {
                    "frame": {"type": "integer"},
                    "output_path": {"type": "string", "description": "Absolute path, e.g. C:/tmp/frame.png"},
                },
                "required": ["output_path"],
            },
        ),
        Tool(
            name="blender_render_animation",
            description="Render the full animation frame range to disk.",
            inputSchema={
                "type": "object",
                "properties": {
                    "frame_start": {"type": "integer"},
                    "frame_end": {"type": "integer"},
                    "output_path": {"type": "string"},
                },
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:

    if name == "blender_execute":
        resp = blender_exec(arguments["code"], strict_json=False)
        return [TextContent(type="text", text=_fmt(resp))]

    elif name == "blender_get_scene":
        code = """
import bpy
objs = [{"name": o.name, "type": o.type, "location": list(o.location)}
        for o in bpy.context.scene.objects]
result = {
    "scene_name": bpy.context.scene.name,
    "frame_current": bpy.context.scene.frame_current,
    "frame_start": bpy.context.scene.frame_start,
    "frame_end": bpy.context.scene.frame_end,
    "object_count": len(objs),
    "objects": objs[:50],
    "render_engine": bpy.context.scene.render.engine,
    "render_resolution": [bpy.context.scene.render.resolution_x,
                          bpy.context.scene.render.resolution_y],
    "fps": bpy.context.scene.render.fps,
}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_clear_scene":
        code = """
import bpy
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
for block in list(bpy.data.meshes) + list(bpy.data.lights) + list(bpy.data.cameras):
    if block.users == 0:
        bpy.data.batch_remove([block])
result = {"cleared": True, "objects_remaining": len(bpy.context.scene.objects)}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_create_object":
        primitive = arguments["primitive"]
        obj_name  = arguments.get("name", primitive.title())
        loc       = arguments.get("location", [0.0, 0.0, 0.0])
        scale     = arguments.get("scale", [1.0, 1.0, 1.0])
        segs      = arguments.get("segments", 32)
        add_calls = {
            "CUBE":     f"bpy.ops.mesh.primitive_cube_add(location={loc})",
            "SPHERE":   f"bpy.ops.mesh.primitive_uv_sphere_add(location={loc}, segments={segs}, ring_count={segs//2})",
            "CYLINDER": f"bpy.ops.mesh.primitive_cylinder_add(location={loc}, vertices={segs})",
            "CONE":     f"bpy.ops.mesh.primitive_cone_add(location={loc}, vertices={segs})",
            "TORUS":    f"bpy.ops.mesh.primitive_torus_add(location={loc})",
            "PLANE":    f"bpy.ops.mesh.primitive_plane_add(location={loc})",
            "EMPTY":    f"bpy.ops.object.empty_add(location={loc})",
        }
        code = f"""
import bpy
{add_calls[primitive]}
obj = bpy.context.active_object
obj.name = {obj_name!r}
obj.scale = {scale}
result = {{"name": obj.name, "type": obj.type, "location": list(obj.location)}}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_add_light":
        lt       = arguments["light_type"]
        obj_name = arguments.get("name", f"{lt.title()}_Light")
        loc      = arguments.get("location", [0.0, 0.0, 5.0])
        energy   = arguments.get("energy", 10.0)
        color    = arguments.get("color", [1.0, 1.0, 1.0])
        radius   = arguments.get("radius", 0.1)
        code = f"""
import bpy
bpy.ops.object.light_add(type={lt!r}, location={loc})
o = bpy.context.active_object
o.name = {obj_name!r}
o.data.energy = {energy}
o.data.color = {color[:3]}
if hasattr(o.data, 'shadow_soft_size'):
    o.data.shadow_soft_size = {radius}
result = {{"name": o.name, "type": {lt!r}, "energy": {energy}, "location": list(o.location)}}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_set_camera":
        loc      = arguments["location"]
        look_at  = arguments["look_at"]
        lens     = arguments.get("lens", 50.0)
        cam_name = arguments.get("name", "Camera")
        code = f"""
import bpy, mathutils
cam_obj = bpy.data.objects.get({cam_name!r})
if cam_obj is None or cam_obj.type != 'CAMERA':
    bpy.ops.object.camera_add(location={loc})
    cam_obj = bpy.context.active_object
    cam_obj.name = {cam_name!r}
else:
    cam_obj.location = {loc}
cam_obj.data.lens = {lens}
bpy.context.scene.camera = cam_obj
direction = mathutils.Vector({look_at}) - mathutils.Vector({loc})
cam_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
result = {{"name": cam_obj.name, "location": list(cam_obj.location),
           "rotation_euler": [round(r, 4) for r in cam_obj.rotation_euler],
           "lens_mm": cam_obj.data.lens}}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_set_material":
        obj_name  = arguments["object_name"]
        mat_name  = arguments["material_name"]
        color     = arguments["color"]
        emission  = arguments.get("emission_strength", 0.0)
        alpha     = arguments.get("alpha", 1.0)
        roughness = arguments.get("roughness", 0.5)
        metallic  = arguments.get("metallic", 0.0)
        rgba      = (color[:3] + [alpha]) if len(color) < 4 else color[:4]
        code = f"""
import bpy
obj = bpy.data.objects.get({obj_name!r})
if obj is None:
    result = {{"status": "error", "message": "Object not found: {obj_name}"}}
else:
    mat = bpy.data.materials.get({mat_name!r}) or bpy.data.materials.new(name={mat_name!r})
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    out  = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
    mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value    = {rgba}
    bsdf.inputs["Roughness"].default_value     = {roughness}
    bsdf.inputs["Metallic"].default_value      = {metallic}
    bsdf.inputs["Alpha"].default_value         = {alpha}
    if {emission} > 0:
        bsdf.inputs["Emission Color"].default_value    = {rgba[:3] + [1.0]}
        bsdf.inputs["Emission Strength"].default_value = {emission}
    if {alpha} < 1.0:
        mat.blend_method = 'BLEND'
    if obj.data and hasattr(obj.data, 'materials'):
        if obj.data.materials: obj.data.materials[0] = mat
        else: obj.data.materials.append(mat)
    result = {{"object": obj.name, "material": mat.name}}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_set_keyframe":
        obj_name = arguments["object_name"]
        frame    = arguments["frame"]
        loc, rot, sc = arguments.get("location"), arguments.get("rotation_euler"), arguments.get("scale")
        parts, keyed = [], []
        if loc:
            parts.append(f"obj.location = {loc}; obj.keyframe_insert('location', frame={frame})")
            keyed.append("location")
        if rot:
            parts.append(f"obj.rotation_euler = {rot}; obj.keyframe_insert('rotation_euler', frame={frame})")
            keyed.append("rotation_euler")
        if sc:
            parts.append(f"obj.scale = {sc}; obj.keyframe_insert('scale', frame={frame})")
            keyed.append("scale")
        body = "\n    ".join(parts) if parts else "pass"
        code = f"""
import bpy
obj = bpy.data.objects.get({obj_name!r})
if obj is None:
    result = {{"status": "error", "message": "Object not found: {obj_name}"}}
else:
    bpy.context.scene.frame_set({frame})
    {body}
    result = {{"object": obj.name, "frame": {frame}, "keyed": {keyed}}}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=True)))]

    elif name == "blender_set_render_settings":
        lines = ["import bpy", "r = bpy.context.scene.render", "s = bpy.context.scene"]
        applied = {}
        mapping = {
            "engine":       "r.engine = {!r}",
            "resolution_x": "r.resolution_x = {}",
            "resolution_y": "r.resolution_y = {}",
            "fps":          "r.fps = {}",
            "frame_start":  "s.frame_start = {}",
            "frame_end":    "s.frame_end = {}",
            "output_path":  "r.filepath = {!r}",
            "output_format":"r.image_settings.file_format = {!r}",
        }
        for key, tmpl in mapping.items():
            if key in arguments:
                lines.append(tmpl.format(arguments[key]))
                applied[key] = arguments[key]
        if "samples" in arguments:
            n = arguments["samples"]
            lines.append(f"if r.engine=='CYCLES': bpy.context.scene.cycles.samples={n}\n"
                         f"else:\n"
                         f"    try: bpy.context.scene.eevee.taa_render_samples={n}\n"
                         f"    except: pass")
            applied["samples"] = n
        lines.append(f"result = {json.dumps(applied)}")
        return [TextContent(type="text", text=_fmt(blender_exec("\n".join(lines), strict_json=True)))]

    elif name == "blender_render_frame":
        frame       = arguments.get("frame")
        output_path = arguments["output_path"]
        frame_code  = f"bpy.context.scene.frame_set({frame})" if frame is not None else ""
        code = f"""
import bpy
{frame_code}
bpy.context.scene.render.filepath = {output_path!r}
bpy.ops.render.render(write_still=True)
result = {{"rendered_frame": bpy.context.scene.frame_current, "output": {output_path!r}}}
"""
        return [TextContent(type="text", text=_fmt(blender_exec(code, strict_json=False)))]

    elif name == "blender_render_animation":
        lines = ["import bpy", "s = bpy.context.scene"]
        if "frame_start" in arguments:
            lines.append(f"s.frame_start = {arguments['frame_start']}")
        if "frame_end" in arguments:
            lines.append(f"s.frame_end = {arguments['frame_end']}")
        if "output_path" in arguments:
            lines.append(f"s.render.filepath = {arguments['output_path']!r}")
        lines += [
            "bpy.ops.render.render(animation=True)",
            "result = {'frame_start': s.frame_start, 'frame_end': s.frame_end, 'output': s.render.filepath}",
        ]
        return [TextContent(type="text", text=_fmt(blender_exec("\n".join(lines), strict_json=True)))]

    return [TextContent(type="text", text=f"Unknown tool: {name}")]


async def main():
    async with mcp.server.stdio.stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
