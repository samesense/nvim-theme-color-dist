from __future__ import annotations

import base64
import binascii
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError
from .preview import ASSETS, render

MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 25_000_000
ELEMENTS = set("base mantle crust surface0 surface1 surface2 overlay0 overlay1 overlay2 text subtext0 subtext1 rosewater flamingo pink mauve red maroon peach yellow green teal sky sapphire blue lavender".split())


def work_root() -> Path:
    return Path(os.environ.get("NVIM_THEME_MCP_OUTPUT", "~/Library/Application Support/nvim-theme-mcp/jobs")).expanduser().resolve()


def read_photo(image_path: str | None = None, image_base64: str | None = None) -> Image.Image:
    if (image_path is None) == (image_base64 is None):
        raise ValueError("Provide exactly one of image_path or image_base64.")
    if image_base64 is not None:
        if len(image_base64) > (MAX_BYTES * 4 // 3 + 1024):
            raise ValueError("Image must be at most 20 MiB.")
        if image_base64.startswith("data:"):
            header, _, image_base64 = image_base64.partition(",")
            if not header.startswith("data:image/") or not header.endswith(";base64"):
                raise ValueError("Expected an image base64 data URI.")
        try:
            data = base64.b64decode(image_base64, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Invalid base64 image.") from exc
    else:
        path = Path(image_path).expanduser()
        if not path.is_file():
            raise ValueError("Image path must point to a local file.")
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Image must contain between 1 byte and 20 MiB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise ValueError("Image must be at most 25 megapixels.")
                image.load()
                image = ImageOps.exif_transpose(image).convert("RGBA")
                background = Image.new("RGBA", image.size, "white")
                image = Image.alpha_composite(background, image).convert("RGB")
                image.thumbnail((1600, 1600))
                return image
    except (UnidentifiedImageError, OSError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise ValueError("Cannot decode image; use a valid PNG, JPEG or WebP photo.") from exc


def run_step(script: str, args: list[str], directory: Path):
    packaged = Path(__file__).parent / "pipeline" / script
    checkout = Path(__file__).resolve().parents[2] / "src/bin" / script
    script_path = packaged if packaged.exists() else checkout
    # Upstream uses NumPy sampling: seed in each isolated subprocess for repeatable results.
    runner = "import runpy,sys,numpy as np; np.random.seed(0); p=sys.argv.pop(1); runpy.run_path(p,run_name='__main__')"
    with (directory / f"{script}.log").open("w") as log:
        result = subprocess.run([sys.executable, "-c", runner, str(script_path), *args], cwd=directory,
                                stdout=log, stderr=subprocess.STDOUT, timeout=120)
    if result.returncode:
        raise RuntimeError(f"Theme generation failed at {script}; see {directory / (script + '.log')}")


def contrast(a: str, b: str) -> float:
    def luminance(color):
        rgb = [int(color[i:i+2], 16)/255 for i in (1, 3, 5)]
        linear = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in rgb]
        return sum(c*w for c, w in zip(linear, (.2126, .7152, .0722)))
    lo, hi = sorted([luminance(a), luminance(b)])
    return (hi+.05)/(lo+.05)


def generate(image_path: str | None = None, image_base64: str | None = None, name: str = "photo") -> dict:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", name):
        raise ValueError("name must be 1–48 letters, digits, underscores or hyphens, starting with a letter or digit.")
    image = read_photo(image_path, image_base64)
    job_id = uuid.uuid4().hex
    job = work_root() / job_id
    job.mkdir(parents=True, mode=0o700)
    source = job / "source.png"
    image.save(source)
    options = []
    for mode, flavour in (("dark", "mocha"), ("light", "latte")):
        directory = job / mode
        directory.mkdir()
        constraints = str(ASSETS / "constraints.json")
        pool, assignment, polished = [str(directory / f) for f in ("colors.csv", "assigned.json", "palette.json")]
        run_step("extract_colors.py", [str(source), "--constraints-json", constraints,
                 "--palette", flavour, "--out-csv", pool], directory)
        run_step("assign_elements.py", [pool, "--constraints-json", constraints,
                 "--theme-name", name, "--out-json", assignment], directory)
        run_step("fill_gaps.py", ["--assignments-json", assignment, "--color-pool-csv", pool,
                 "--constraints-json", constraints, "--out-json", polished, "--no-render"], directory)
        assigned = json.loads(Path(polished).read_text())["assigned"]
        colors = {key: value["hex"] for key, value in assigned.items() if value is not None}
        fallback_elements = sorted(ELEMENTS - colors.keys())
        # Degenerate inputs may not supply enough unique candidates even after gap filling.
        baseline = dict(re.findall(r'(\w+)\s*=\s*"(#[0-9a-fA-F]{6})"',
                                  (ASSETS / f"lua/catppuccin/palettes/{flavour}.lua").read_text()))
        for key in fallback_elements:
            colors[key] = baseline[key]
        if any(not re.fullmatch(r"#[0-9a-fA-F]{6}", v) for v in colors.values()):
            raise RuntimeError(f"Incomplete palette; inspect {polished}")
        # Sparse/monochrome images can produce weak text contrast. Ensure basic readability.
        if contrast(colors["base"], colors["text"]) < 4.5:
            colors["text"] = max(("#ffffff", "#000000"), key=lambda v: contrast(colors["base"], v))
        palette_file = directory / "colors.json"
        palette_file.write_text(json.dumps(colors, indent=2))
        lua = directory / "theme.lua"
        entries = ",\n".join(f'      {key} = "{value}"' for key, value in sorted(colors.items()))
        lua.write_text(f'-- Generated from {name}; requires catppuccin/nvim\nrequire("catppuccin").setup({{\n  flavour = "{flavour}",\n  color_overrides = {{\n    {flavour} = {{\n{entries}\n    }},\n  }},\n}})\nvim.cmd("colorscheme catppuccin-{flavour}")\n')
        preview = render(source, colors, flavour, directory)
        options.append(dict(mode=mode, flavour=flavour, colors=colors, preview_path=str(preview),
                            lua_path=str(lua), palette_path=str(palette_file),
                            fallback_elements=fallback_elements,
                            text_contrast=round(contrast(colors["base"], colors["text"]), 2)))
    manifest = dict(job_id=job_id, name=name, source_path=str(source), options=options)
    (job / "result.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def get_job(job_id: str) -> dict:
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid job_id.")
    path = work_root() / job_id / "result.json"
    if not path.is_file():
        raise ValueError("Unknown or incomplete job.")
    return json.loads(path.read_text())
