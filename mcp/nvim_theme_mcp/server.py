"""Local stdio MCP: photos in, dark/light preview images and themes out."""
import asyncio
import json

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations
from .generator import generate, get_job

server = FastMCP("nvim-theme-mcp", instructions=(
    "Generate two Neovim themes from a photo: one dark, one light. "
    "Use image_base64 for an uploaded attachment or image_path for a file on the Mac. "
    "The tool returns both preview images inline, palette JSON and ready-to-load Lua paths."
))
lock = asyncio.Lock()


def content(result):
    return [json.dumps(result, indent=2), *[Image(path=option["preview_path"]) for option in result["options"]]]


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False), structured_output=False)
async def generate_theme_options(image_path: str | None = None, image_base64: str | None = None,
                                 name: str = "photo") -> list:
    """Upload a base64 photo (raw or data URI), or read a Mac file; return dark then light PNG previews.

    Exactly one image input is required. Limit: 20 MiB / 25 megapixels.
    Each option also includes its colors, text contrast, palette JSON path and executable Catppuccin Lua path.
    Jobs are saved locally. Existing editor configuration is never modified.
    """
    async with lock:
        result = await asyncio.to_thread(generate, image_path, image_base64, name)
    return content(result)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False), structured_output=False)
async def get_theme_options(job_id: str) -> list:
    """Return the saved dark/light images and theme artifacts for a previous job_id."""
    return content(await asyncio.to_thread(get_job, job_id))


def main():
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
