# blender-lab-mcp-bridge

**MCP bridge connecting Claude Code (and any MCP client) to the official [Blender Lab MCP addon](https://www.blender.org/lab/mcp-server/).**

> **Fixes the `Incomplete JSON response received` error** seen when using `uvx blender-mcp` (community package) with the official Blender Lab addon in Blender 5.1+.

---

## The problem

The community `blender-mcp` package (`uvx blender-mcp`) was written for the community Blender addon, which uses a WebSocket protocol. The **official Blender Lab MCP addon** (ships with Blender 5.1+) uses a completely different wire format:

```
# Official Blender Lab addon protocol (this bridge)
TCP socket localhost:9876
Request:  {"type": "execute", "code": "...", "strict_json": true}\0
Response: {"status": "ok", "result": {...}}\0

# Community addon protocol (uvx blender-mcp)
WebSocket — incompatible
```

When you run `uvx blender-mcp` against the official Blender Lab addon you get:

```
Incomplete JSON response received
```

This bridge speaks the correct protocol.

---

## Quick start

**1. Install the Blender Lab MCP addon**

In Blender 5.1+: `Edit > Preferences > Extensions > Get Extensions`, search **"MCP"**, install the Blender Lab addon, enable it, then click **Start MCP Server** in the addon preferences. The server listens on `localhost:9876`.

**2. Install dependencies**

```bash
pip install mcp
```

**3. Register with Claude Code**

```bash
# Add once — Claude Code will launch the bridge automatically
claude mcp add blender python /path/to/bridge.py
```

**4. Use it**

Open a new Claude Code session and the Blender tools will be available.

---

## Tools

| Tool | Description |
|---|---|
| `blender_execute` | Run arbitrary Python in Blender (`result = {...}` to return data) |
| `blender_get_scene` | Scene summary: objects, render settings, frame range |
| `blender_clear_scene` | Delete all mesh objects, lights, and cameras |
| `blender_create_object` | Add a mesh primitive (CUBE, SPHERE, CYLINDER, CONE, TORUS, PLANE, EMPTY) |
| `blender_add_light` | Add a SUN, POINT, SPOT, or AREA light with energy and color |
| `blender_set_camera` | Position and aim the camera at a target point |
| `blender_set_material` | Create/assign a Principled BSDF material with color, emission, alpha |
| `blender_set_keyframe` | Insert location/rotation/scale keyframes at a frame |
| `blender_set_render_settings` | Engine, resolution, FPS, frame range, samples, output format |
| `blender_render_frame` | Render one frame to a file |
| `blender_render_animation` | Render the full frame range to disk |

---

## Configuration

Environment variables (all optional):

| Variable | Default | Description |
|---|---|---|
| `BLENDER_HOST` | `127.0.0.1` | Blender addon host |
| `BLENDER_PORT` | `9876` | Blender addon port |
| `BLENDER_TIMEOUT` | `30` | Socket timeout in seconds |

```bash
# Remote Blender instance example
claude mcp add blender \
  --env BLENDER_HOST=192.168.1.10 \
  --env BLENDER_PORT=9876 \
  -- python /path/to/bridge.py
```

---

## Protocol details

The Blender Lab MCP addon (`projects.blender.org/lab/blender_mcp`) runs a TCP server inside Blender. Each request is a JSON object terminated by a null byte (`\0`):

```python
# Request
{"type": "execute", "code": "<python>", "strict_json": true}\0

# Response
{"status": "ok", "result": {"key": "value"}}\0
# or
{"status": "error", "message": "..."}\0
```

The `code` field is executed inside Blender with `exec()`, and the code must assign a dict to a variable named `result`. `strict_json=true` causes Blender to validate the result is JSON-serialisable; `false` uses `repr()` as a fallback.

---

## Why not uvx blender-mcp?

The [`ahujasid/blender-mcp`](https://github.com/ahujasid/blender-mcp) community package and its Blender addon predate the official Blender Lab addon. They use a different protocol. If you have Blender 5.1+ with the official Blender Lab MCP addon, you need this bridge — not `uvx blender-mcp`.

See also: [ahujasid/blender-mcp issue #256](https://github.com/ahujasid/blender-mcp/issues/256)

---

## License

MIT
