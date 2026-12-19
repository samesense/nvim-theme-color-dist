# Photo → Neovim themes MCP

A local Mac MCP server built from `nvim-theme-color-dist`'s newest branch, `maul` at
`7e1de9d`. Upload a photo and receive **one dark and one light theme**, each with a
PNG preview showing the source image, swatches, and syntax-colored code, plus
palette JSON and ready-to-load Catppuccin Lua.

The server uses the upstream extraction → assignment → gap-filling scripts, forced
to `mocha` and `latte`. Each step runs in a separate, seeded Python process. It
bundles the learned constraints and pinned Catppuccin runtime; Docker, Nextflow,
Snakemake, Neovide and Screen Recording permission are unnecessary.

## Run on your Mac

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), Neovim 0.10+ (`brew
install neovim`). From the repository root:

```sh
uv sync --locked
uv run --locked nvim-theme-mcp
```

This starts a **stdio server**. It waits for an MCP client; it is not a web page or
an HTTP upload service. The client launches it on demand. Images stay on your Mac;
the client receives image content and may send that content to its model provider.
No network calls occur during theme generation.

For an MCP client with JSON configuration (e.g. Claude Desktop), add this entry to
its `mcpServers` object, substituting your checkout's absolute path:

```json
{
  "mcpServers": {
    "nvim-themes": {
      "command": "/absolute/path/to/nvim-theme-color-dist/.venv/bin/nvim-theme-mcp",
      "args": []
    }
  }
}
```

A ready-to-use configuration for this checkout is in `mcp-client.json` at the repo
root. For Codex, the equivalent `config.toml` entry is:

```toml
[mcp_servers.nvim-themes]
command = "/absolute/path/to/nvim-theme-color-dist/.venv/bin/nvim-theme-mcp"
tool_timeout_sec = 300
```

The Mac must have `nvim` on the MCP process's PATH. The provided checkout config
includes Homebrew's Apple Silicon and Intel executable locations. Existing client
configuration is not modified by setup. Restart/reconnect your MCP client after
adding the entry.

## Tools

`generate_theme_options(image_path?, image_base64?, name="photo")`

Pass **exactly one** input:

- `image_path`: absolute path to a file readable by this Mac.
- `image_base64`: raw base64 or `data:image/png;base64,...` for an uploaded photo.

Clients must forward attachment bytes explicitly; an attachment in a chat is not
automatically visible to a local MCP server. A remote agent can submit bytes
through its connected MCP client; a path on the remote machine will not work.

Limit: 20 MiB encoded file bytes, 25 megapixels. Pillow-supported images such as
PNG, JPEG and WebP work; HEIC is not bundled. Orientation is normalized,
transparency is composited on white, and the working copy is reduced to 1600px.
Names allow letters, digits, underscores and hyphens (1–48 characters).

Example arguments:

```json
{"image_path": "/Users/you/Pictures/photo.jpg", "name": "evening"}
```

The result contains a JSON text block followed by **two MCP `image/png` content
blocks**, always dark then light. JSON includes `job_id` and each option's
`colors`, `flavour`, `preview_path`, `lua_path`, `palette_path`, and
`text_contrast` (WCAG text/base ratio).

`get_theme_options(job_id)` returns the same saved results and images.

Jobs are retained under `~/Library/Application Support/nvim-theme-mcp/jobs/`.
Set `NVIM_THEME_MCP_OUTPUT` to choose another directory. Each job has its own UUID
folder, intermediate artifacts and diagnostic logs. Delete old job folders when
no longer needed. Failed jobs retain logs but cannot be retrieved as completed
results. Requests are serialized per server process; each pipeline step has a
120-second timeout, and each renderer has a 30-second timeout. Set your client's
tool timeout to 300 seconds or higher.

## Use a generated theme

With `catppuccin/nvim` installed in Neovim, run:

```vim
:luafile /absolute/path/from/lua_path/theme.lua
```

This applies the chosen palette to the current Neovim session. The MCP does not
edit your Neovim configuration or install plugins in your editor.

## Preview fidelity and limitations

The layout follows the Maul gallery's source-photo + swatches + editor demo.
A clean **headless Neovim resolves Catppuccin and Vim Python syntax colors**, then
Pillow draws an editor-style card. This is a rendered preview, not a desktop
screenshot: font metrics, Treesitter, plugins and your editor layout can differ.

The existing algorithm may synthesize missing hues when a photograph lacks colors
needed for all semantic roles. If roles remain empty, matching Catppuccin defaults
complete the palette; `fallback_elements` reports these roles for each option.
The final text/base pair is adjusted if needed to
reach a 4.5:1 ratio. Other accents, comments and UI pairs are not guaranteed to meet
that ratio. A palette is an initial theme proposal, not a full accessibility audit.

## Develop and verify

```sh
uv run --locked pytest -q
uv build
```

Tests exercise a real stdio MCP session: upload base64 → generate two themes →
decode both PNG response blocks → retrieve the saved job. Input rejection and job
ID validation are covered separately. Nothing is written to your editor setup.

The root Python project is new; the legacy `src/pyproject.toml` remains the analysis
environment. Wheel builds include the three original `src/bin/` pipeline scripts.
To regenerate packaged constraints after updating the bundled Catppuccin palettes:

```sh
uv run --locked python scripts/build_mcp_constraints.py
```

The rebuild uses upstream analysis scripts with scikit-image's CIELAB conversion
(the same conversion used by image extraction), so it requires no ignored raw or
intermediate data. See `nvim_theme_mcp/assets/PROVENANCE.md` for pinned sources.


## Remote use through a tunnel (e.g. ChatGPT)

The same server can serve streamable HTTP on loopback, for exposure through
an authenticated tunnel such as the OpenAI Secure MCP Tunnel:

```sh
NVIM_THEME_MCP_OUTPUT="$PWD/.mcp-jobs" \
PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" \
.venv/bin/nvim-theme-mcp --transport streamable-http --host 127.0.0.1 --port 8766 --remote
```

Point the tunnel client at `http://127.0.0.1:8766/mcp`. The server refuses
non-loopback binds: it has no auth of its own, so the tunnel is the auth
boundary and the port must never be exposed directly.

`--remote` hardens the tool surface for remote callers:

- `image_path` is rejected, so a remote caller cannot read image files off
  the Mac; photos must arrive as `image_base64`.
- Results omit local filesystem paths and carry each theme's Lua inline
  (`options[].lua`), since a remote caller cannot open `lua_path`.

Jobs still land in `NVIM_THEME_MCP_OUTPUT` (or the default Application
Support directory), and generation still makes no network calls.
