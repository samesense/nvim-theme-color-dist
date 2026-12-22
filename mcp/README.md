# Photo → Neovim themes MCP

A local Mac MCP server built from `nvim-theme-color-dist`'s newest branch, `maul` at
`7e1de9d`. Upload a photo and receive **one dark and one light theme**, each with a
PNG preview showing the source image, swatches with names and hex codes, and
syntax-colored code, plus palette JSON and ready-to-load Catppuccin Lua.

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

## Google Drive export layout

When saving a generated theme to Google Drive, use one folder per theme under the
existing `nvim-themes` folder. Keep its source and outputs together:

```text
nvim-themes/<theme-name>/
  <theme-name>-source.png
  <theme-name>-dark.png
  <theme-name>-light.png
  <theme-name>-dark.lua
  <theme-name>-light.lua
```

Use the original uploaded photo when it is available (retain its actual extension);
otherwise upload the job's `source.png`, the normalized PNG working copy retained
by the pipeline. Do not upload the preview card as the source photo.

The agent performs Drive exports using its connected Google Drive tools; the MCP
itself does not hold Drive credentials or automatically upload files. Locate the
existing themes folder, reuse a matching theme subfolder, and include the source
photo along with both previews and Lua files. Preserve file IDs when moving
existing outputs; remove only verified source parents. Read back the destination
folder to verify all five files are present before returning its link.

## Assess potential before making a theme

When the user asks “would this make a good theme?” or “how suitable is this
photo?”, call `assess_theme_potential` first. It accepts exactly one `image_path`
or `image_base64` with the same input limits as generation; remote callers must
send base64. This tool only analyzes pixels in memory. It does not run the
extraction/assignment pipeline, render images, create jobs or upload files.
Generating themes remains a separate action requested by the user.

Both assessment and generation accept optional `crop=[left, top, right, bottom]`
fractions within 0..1 (after orientation normalization). Use the same crop for
both calls. No crop is applied automatically: neutral-border advice can mistake
intentional artwork for surrounding wall, so the agent should inspect the photo.

Potential results contain a **0–100 heuristic for each dark/light option**, role
coverage, possible missing roles and crop advice. Version `themeability-v1` samples
at most 128×128 pixels. Background/surface/overlay/text weights are 20/10/10/20%;
the four accent-role weights are 10% each. A role reaches full support at 2% pixel
coverage. Core roles use learned Catppuccin L* bands expanded by 10 and a chroma
ceiling max(q90+10,25). Accents use the L* band, chroma >=12, and learned hue bands
expanded by 20 degrees, clamped to 30–90 degrees half-width. Coverage below 0.2%
raises a missing-role note. These are estimates of direct source support, not a
prediction of personal preference or a guarantee of the final result.

Every newly generated option contains `quality` with a score, component breakdown,
measurements and warnings. `source_potential` is also saved with the job.
`assess_theme_quality(job_id)` evaluates saved results, including old jobs, without
regenerating them or changing their files. It returns:

- **Usability:** 45% readability, 35% syntax-accent separation, 20% UI layering.
  Main text targets 4.5:1; a failure caps the total below 50. Comments target 3:1
  using the resolved Neovim comment color, or overlay0 as a labeled estimate when
  syntax metadata is unavailable. Secondary text and accent contrast target 4.5:1.
  Readability weights main text/secondary text/comments/accents at 50/15/15/20%.
  Accent separation averages pair distances, saturating at CIELAB deltaE76=18;
  pairs below 12 are flagged. UI layers check base→surface0→surface1→surface2 in
  the expected dark/light direction, reaching full credit at L* gaps of 5.
- **Source fidelity, separately:** fraction of output colors within deltaE76=12
  of a sampled source pixel, nearest-source distances and known fallback roles.
  This estimates color adjustment; it does not identify exact synthesis provenance.

Scores are versioned, deterministic, initially uncalibrated heuristics. A dark/light
score difference below 5 recommends either mode. These are not aesthetic ratings or an
accessibility certification. They do not yet simulate color-vision deficiencies,
cover every highlight/plugin, or measure layout-specific readability. A useful
monochrome theme can have low source suitability for this multicolor pipeline.

## Seeded variation and diversity selection

Generation now tries **four candidates per dark/light mode** by default and still
returns one image for each mode. Each candidate has a seed, independent extraction
sampling, and seeded choices among the existing valid assignments. Structural
selection samples among the 64 best valid structures within 8 objective units of
the optimum, weighted by exp(-cost gap/3). Accents sample among the top four
surviving ranked candidates with weights 55/25/13/7. No role constraints or
feasibility checks are widened. The legacy assignment CLI stays deterministic
unless `--selection-seed` is supplied.

Among candidates within 8 quality points of the best, keep those within 15
source-fidelity points of that group's best. Choose the one with the greatest
minimum distance from saved same-mode palettes. Distance is weighted mean
CIELAB deltaE76: 35% background, 20% surfaces, 10% text, 35% seven syntax accents.
Without comparison history, prefer quality, then fidelity. Candidate summaries
report eligibility, scores, distance, selected seed and distinct candidate count.
`limited_novelty` is true when all candidates have the same measured palette or
the selected candidate's nearest-history distance is below 6. These distances
and tolerances are initial heuristics, not a guarantee of visual uniqueness.

Additional `generate_theme_options` arguments:

- `seed`: optional integer 0..4294967295. Omit for a new random master seed.
- `candidate_count`: integer 1..8 per mode (default 4).
- `history_job_ids`: optional list of up to 100 saved job IDs. Omit to compare
  against the latest 100 completed local jobs; pass `[]` to ignore history.

The result saves the master seed, candidate count, comparison job IDs and selected
candidate seeds. **Exact replay** requires the same photo, crop, master seed,
candidate count, reported `history_job_ids`, and unchanged code/constraints. A seed
alone reproduces candidate colors; history changes can change which is selected.
Malformed automatic-history entries are skipped; explicitly requested missing or
invalid comparison jobs cause an error. Preflight assessment remains analysis only.

This compares against local saved jobs, including the jobs underlying our current
Drive exports. It does not access Google Drive or upload anything automatically.
Unselected candidate artifacts remain in the job directory for inspection. More
candidates take longer and use more disk space; adjust the client's tool timeout
if necessary. The Mocha/Latte constraint profiles and their fixed mauve behavior
remain unchanged for this experiment.

## Theme potential, variation potential and novelty

Preflight now reports two independent concepts for each mode. The existing
`score` remains **theme potential** (the `themeability-v1` method is unchanged).
The new `variation_potential` report estimates whether the source has alternative
background and accent choices under the current role profiles. The combined
report has `report_version="source-report-v2"`.

Variation uses the same in-memory 128px sampling limit and role bands as preflight,
with nearest-neighbor sampling to avoid inventing new colors at resized edges.
Quantize Lab cells at 8/10/10, merge nearby cell centers within deltaE76=12,
and count groups covering at least 0.2% of the whole sampled image (minimum two
pixels). One choice gives no variation credit; four reach full credit. Weight
background choices at 50% and the mean of four accent-role alternatives at 50%.
Roles whose L*, chroma and hue ranges are effectively fixed are capped at one
choice. The report lists counts, fixed roles and warnings, with low/medium/high
bands at 0/40/75. It is versioned `variation-potential-v1`, uncalibrated, and
estimates source alternatives rather than enumerating feasible final palettes.
No theme generation, disk writes or Drive uploads occur in preflight.

Generated options now show **`quality`, `source_fidelity` and `novelty`** as
separate top-level fields. The nested `quality.source_fidelity` remains for
compatibility. Novelty is the distance already used for selection, now presented
as `novelty-v1`: 0 distance scores 0; distance >=20 scores 100. Below 6 is
similar, 6–12 moderate, >=12 distinct. These are uncalibrated scales.
No same-mode comparison history returns `score=null`, `rating="unavailable"`.
A familiar palette can still have high quality; novelty never changes that score.

`assess_theme_quality(job_id, history_job_ids?)` now returns the same three
concepts separately for old and new jobs. By default novelty uses the current
local library, excluding the assessed job itself. Pass an explicit history list
to select the comparison set; `[]` gives no comparison. New generation saves
novelty against its original selection history, so later library changes can
change reassessed novelty while the saved generation report stays unchanged.

To obtain more novelty from something already made, call
`regenerate_theme_options(job_id, seed?, candidate_count=4, history_job_ids?)`.
It reuses the source photo retained on the Mac, creates a new job and preserves
the original outputs. The saved source is already oriented/cropped and is not
cropped again. The new result records `source_job_id` and `inherited_crop`.
Selection uses the same quality/fidelity tolerances and current constraints;
some sources will continue to yield similar themes. Generate variants only when
the user asks for them. Drive export remains a separate agent action, with the
source and outputs together in their own theme folder.
