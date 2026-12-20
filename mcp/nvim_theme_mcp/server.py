"""MCP server: photos in, dark/light preview images and themes out.

Defaults to a local stdio server. With ``--transport streamable-http`` it
serves streamable HTTP on loopback only, for exposure through a tunnel
(e.g. the OpenAI Secure MCP Tunnel) that provides the auth boundary.
Pass ``--remote`` in that setup: ``image_path`` is then rejected so a
remote caller cannot read image files off this Mac, and results carry
the Lua inline instead of local filesystem paths.
"""
import argparse
import asyncio
import copy
import json
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations
from .generator import generate, get_job, prepare_photo
from .assessment import assess_potential, assess_quality

# A 20 MiB image is ~27 MiB of base64; FastMCP's 4 MiB default body cap
# would reject most real photos over HTTP.
MAX_BODY_BYTES = 32 * 1024 * 1024

server = FastMCP("nvim-theme-mcp", instructions=(
    "When the user asks whether a photo would make a good theme, use assess_theme_potential first. "
    "Assessment does not generate themes or save files. Generate only when the user asks to make themes. "
    "Use assess_theme_quality for a saved theme. Scores are explainable heuristics, not aesthetic ratings. "
    "Generate two Neovim themes from a photo: one dark, one light. "
    "Use image_base64 for an uploaded attachment, or image_path for a file "
    "on the Mac when the server is local. The tool returns both preview "
    "images inline, palette JSON and ready-to-load Catppuccin Lua."
), max_request_body_size=MAX_BODY_BYTES)
lock = asyncio.Lock()

REMOTE = os.environ.get("NVIM_THEME_MCP_REMOTE") == "1"


def content(result):
    payload = copy.deepcopy(result)
    for option in payload["options"]:
        lua_path = Path(option["lua_path"])
        if lua_path.is_file():
            option["lua"] = lua_path.read_text()
        if REMOTE:
            for key in ("preview_path", "lua_path", "palette_path"):
                option.pop(key, None)
    if REMOTE:
        payload.pop("source_path", None)
    return [json.dumps(payload, indent=2),
            *[Image(path=option["preview_path"]) for option in result["options"]]]


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False), structured_output=False)
async def generate_theme_options(image_path: str | None = None, image_base64: str | None = None,
                                 name: str = "photo", crop: list[float] | None = None) -> list:
    """Upload a base64 photo (raw or data URI), or read a Mac file; return dark then light PNG previews.

    Exactly one image input is required. Limit: 20 MiB / 25 megapixels.
    On a remote/tunnel server image_path is disabled; send image_base64.
    Each option also includes its colors, text contrast, inline Lua, and
    (locally) palette JSON and Lua file paths.
    Results include source_potential and separate quality/source_fidelity scores per option.
    Optional crop is [left, top, right, bottom] fractions in 0..1, matching preflight.
    Jobs are saved locally. Existing editor configuration is never modified.
    """
    if REMOTE and image_path is not None:
        raise ValueError(
            "image_path is disabled on this remote server; send the photo as image_base64 instead.")
    async with lock:
        result = await asyncio.to_thread(generate, image_path, image_base64, name, crop)
    return content(result)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False), structured_output=False)
async def get_theme_options(job_id: str) -> list:
    """Return the saved dark/light images and theme artifacts for a previous job_id."""
    return content(await asyncio.to_thread(get_job, job_id))


@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
async def assess_theme_potential(image_path: str | None = None, image_base64: str | None = None,
                                 crop: list[float] | None = None) -> dict:
    """Assess whether a photo could make a good dark/light theme BEFORE creating one.

    Does not run theme generation, render previews, save a job, or upload anything.
    Exactly one photo input, with the same limits as generation. Remote mode requires
    image_base64. Optional crop: [left, top, right, bottom] fractions in 0..1.
    Returns heuristic scores, role coverage, missing roles and possible crop advice.
    """
    if REMOTE and image_path is not None:
        raise ValueError("image_path is disabled on this remote server; send image_base64 instead.")
    def assess():
        result = assess_potential(prepare_photo(image_path, image_base64, crop))
        result["crop"] = crop
        return result
    return await asyncio.to_thread(assess)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
async def assess_theme_quality(job_id: str) -> dict:
    """Explain quality of saved dark/light themes without regenerating or modifying them.

    Scores readability, syntax separation and UI layers; reports source fidelity separately.
    Works with jobs made before scoring was added. No previews are created or uploaded.
    """
    def assess():
        from PIL import Image as PILImage
        job = get_job(job_id)
        with PILImage.open(job["source_path"]) as source:
            image = source.convert("RGB")
        options = []
        for option in job["options"]:
            syntax_path = Path(option["preview_path"]).parent / "syntax.json"
            syntax = json.loads(syntax_path.read_text()) if syntax_path.exists() else None
            quality = assess_quality(option["colors"], image, option["mode"],
                                     option.get("fallback_elements", []), syntax)
            options.append(dict(mode=option["mode"], quality=quality))
        return dict(job_id=job_id, source_potential=assess_potential(image), options=options)
    return await asyncio.to_thread(assess)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="nvim-theme-mcp")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1",
                        help="HTTP bind host (loopback only; expose via a tunnel)")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--remote", action="store_true",
                        help="remote/tunnel mode: reject image_path, omit local paths")
    return parser.parse_args(argv)


def main(argv=None):
    global REMOTE
    args = parse_args(argv)
    if args.remote:
        REMOTE = True
    if args.transport == "streamable-http":
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit(
                "Refusing to bind non-loopback without auth; "
                "bind 127.0.0.1 and expose it through a tunnel.")
        server.settings.host = args.host
        server.settings.port = args.port
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
