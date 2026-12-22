import base64
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import subprocess

import pytest
from PIL import Image
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from nvim_theme_mcp.generator import generate, read_photo, get_job
from nvim_theme_mcp.preview import ASSETS


def photo_bytes():
    image = Image.new("RGB", (120, 90))
    image.putdata([(x*255//119, y*255//89, (x+y)*255//208) for y in range(90) for x in range(120)])
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


@pytest.mark.parametrize("kwargs", [{}, {"image_path": "a", "image_base64": "b"},
    {"image_base64": "!!!"}, {"image_base64": base64.b64encode(b"not an image").decode()},
    {"image_path": "/missing-photo.png"}])
def test_rejects_invalid_input(kwargs):
    with pytest.raises(ValueError):
        read_photo(**kwargs)


def test_photo_data_uri():
    image = read_photo(None, "data:image/png;base64," + base64.b64encode(photo_bytes()).decode())
    assert image.size == (120, 90)
    assert image.mode == "RGB"


@pytest.mark.parametrize("job", ["../outside", "0"*31, "G"*32])
def test_invalid_job(job):
    with pytest.raises(ValueError):
        get_job(job)


def test_invalid_name():
    with pytest.raises(ValueError, match="name"):
        generate(image_base64="", name="../../escape")


def test_monochrome_still_returns_complete_options(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIM_THEME_MCP_OUTPUT", str(tmp_path / "jobs"))
    photo = tmp_path / "black.png"
    Image.new("RGB", (32, 32), "black").save(photo)
    result = generate(image_path=str(photo))
    for option in result["options"]:
        assert len(option["colors"]) == 26
        assert option["text_contrast"] >= 4.5
        assert option["fallback_elements"]


async def test_stdio_upload_and_retrieve(tmp_path):
    env = dict(os.environ, NVIM_THEME_MCP_OUTPUT=str(tmp_path))
    params = StdioServerParameters(command=sys.executable, args=["-m", "nvim_theme_mcp.server"], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert {t.name for t in tools.tools} == {"generate_theme_options", "get_theme_options", "assess_theme_potential", "assess_theme_quality", "regenerate_theme_options"}
            preflight = await session.call_tool("assess_theme_potential", {
                "image_base64": base64.b64encode(photo_bytes()).decode()})
            assert not preflight.isError
            assert not json.loads(preflight.content[0].text)["generated"]
            assert not list(tmp_path.iterdir())
            invalid = await session.call_tool("generate_theme_options", {"image_base64": "bad"})
            assert invalid.isError
            result = await session.call_tool("generate_theme_options", {
                "image_base64": base64.b64encode(photo_bytes()).decode(), "name": "upload-test"})
            assert not result.isError, result.content
            assert [c.type for c in result.content] == ["text", "image", "image"]
            manifest = json.loads(result.content[0].text)
            assert [o["mode"] for o in manifest["options"]] == ["dark", "light"]
            for option, block in zip(manifest["options"], result.content[1:]):
                assert option["quality"]["kind"] == "heuristic"
                assert 0 <= option["quality"]["score"] <= 100
                assert option["text_contrast"] >= 4.5
                assert len(option["colors"]) == 26
                assert Path(option["lua_path"]).is_file()
                assert block.mimeType == "image/png"
                image = Image.open(BytesIO(base64.b64decode(block.data)))
                assert image.size == (1440, 930)
                syntax = json.loads((Path(option["preview_path"]).parent / "syntax.json").read_text())
                used_colors = {span["color"] for line in syntax["lines"] for span in line}
                assert len(used_colors) >= 4  # Real syntax highlights, not plain text.
                check = tmp_path / "check.lua"
                check.write_text(
                    f'vim.opt.runtimepath:prepend({json.dumps(str(ASSETS))})\n'
                    f'dofile({json.dumps(option["lua_path"])})\n'
                    f'assert(vim.api.nvim_get_hl(0, {{name="Normal",link=false}}).bg == {int(option["colors"]["base"][1:], 16)})\n'
                    'vim.cmd("qa!")\n')
                process = subprocess.run(["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-l", str(check)],
                    env=dict(os.environ, XDG_CACHE_HOME=str(tmp_path / "cache")), capture_output=True, timeout=20)
                assert process.returncode == 0, process.stderr.decode()
            assert manifest["options"][0]["colors"]["base"] != manifest["options"][1]["colors"]["base"]
            scored = await session.call_tool("assess_theme_quality", {"job_id": manifest["job_id"]})
            assert not scored.isError
            assert json.loads(scored.content[0].text)["options"][0]["quality"] == manifest["options"][0]["quality"]
            retrieved = await session.call_tool("get_theme_options", {"job_id": manifest["job_id"]})
            assert not retrieved.isError
            assert retrieved.content == result.content



async def test_remote_mode_rejects_image_path(monkeypatch):
    from nvim_theme_mcp import server as server_module
    monkeypatch.setattr(server_module, "REMOTE", True)
    with pytest.raises(ValueError, match="image_base64"):
        await server_module.generate_theme_options(image_path="/etc/hosts")


def test_http_args_and_loopback_guard():
    from nvim_theme_mcp.server import main, parse_args
    args = parse_args(["--transport", "streamable-http", "--port", "8766", "--remote"])
    assert (args.transport, args.host, args.port, args.remote) == (
        "streamable-http", "127.0.0.1", 8766, True)
    with pytest.raises(SystemExit, match="non-loopback"):
        main(["--transport", "streamable-http", "--host", "0.0.0.0"])


async def test_http_remote_session(tmp_path):
    """Real streamable-HTTP session in remote mode: tools list, path rejected."""
    import socket
    import time
    import urllib.request
    from mcp.client.streamable_http import streamable_http_client

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, NVIM_THEME_MCP_OUTPUT=str(tmp_path),
               PATH="/opt/homebrew/bin:" + os.environ.get("PATH", ""))
    process = subprocess.Popen(
        [sys.executable, "-m", "nvim_theme_mcp.server",
         "--transport", "streamable-http", "--port", str(port), "--remote"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.time() + 30
        while True:
            if process.poll() is not None:
                raise AssertionError(process.stdout.read())
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/mcp", timeout=2)
            except Exception as exc:  # 4xx/405 still means the server is up
                if getattr(exc, "code", None) is not None:
                    break
                if time.time() > deadline:
                    raise
                time.sleep(0.25)
            else:
                break
        async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {t.name for t in tools.tools} == {
                    "generate_theme_options", "get_theme_options", "assess_theme_potential", "assess_theme_quality", "regenerate_theme_options"}
                rejected = await session.call_tool(
                    "generate_theme_options", {"image_path": "/etc/hosts"})
                assert rejected.isError
                assert "image_base64" in rejected.content[0].text
    finally:
        process.terminate()
        process.wait(timeout=10)
