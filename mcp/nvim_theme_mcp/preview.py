"""Gallery cards using syntax colors resolved by a clean headless Neovim."""
from pathlib import Path
import json
import os
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont, ImageOps

ASSETS = Path(__file__).parent / "assets"
SAMPLE = '''from pathlib import Path
from dataclasses import dataclass

# A palette inspired by your photograph
@dataclass
class Theme:
    name: str
    background: str
    accents: list[str]

    def describe(self) -> str:
        return f"{self.name}: {len(self.accents)} colors"


def load_theme(path: Path) -> Theme:
    if not path.exists():
        raise FileNotFoundError("Choose a palette first")
    return Theme(
        name="Photo palette",
        background="#181825",
        accents=["rose", "sky", "gold"],
    )

print(load_theme(Path("theme.json")))'''


def font(size: int):
    for path in ("/System/Library/Fonts/Menlo.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def render(source: Path, colors: dict, flavour: str, directory: Path) -> Path:
    nvim = shutil.which("nvim")
    if not nvim:
        raise ValueError("Neovim is required. Install it with: brew install neovim")
    syntax = directory / "syntax.json"
    spec = directory / "render.json"
    spec.write_text(json.dumps(dict(runtime=str(ASSETS), flavour=flavour, colors=colors,
                                   compile_path=str(directory / "compiled"),
                                   lines=SAMPLE.splitlines(), output=str(syntax))))
    result = subprocess.run([nvim, "--headless", "-u", "NONE", "-i", "NONE", "-n", "-l",
                             str(ASSETS / "render.lua"), str(spec)],
                            capture_output=True, text=True, timeout=30,
                            env=dict(os.environ, NVIM_LOG_FILE=str(directory / "nvim.log")))
    (directory / "render.log").write_text(result.stdout + result.stderr)
    if result.returncode or not syntax.exists():
        raise RuntimeError(f"Neovim rendering failed; see {directory / 'render.log'}")
    resolved = json.loads(syntax.read_text())
    canvas = Image.new("RGB", (1440, 930), colors["mantle"])
    draw = ImageDraw.Draw(canvas)
    heading, small, mono = font(24), font(14), font(17)
    draw.text((30, 22), f"{'DARK' if flavour == 'mocha' else 'LIGHT'} / PHOTO THEME", font=heading, fill=colors["text"])
    photo = Image.open(source).convert("RGB")
    photo = ImageOps.contain(photo, (340, 400))
    canvas.paste(photo, (30 + (340-photo.width)//2, 80 + (400-photo.height)//2))
    draw.text((30, 508), "SOURCE PALETTE", font=small, fill=colors["subtext1"])
    swatches = ["base", "surface0", "surface1", "overlay1", "text", "red", "peach", "yellow", "green", "teal", "blue", "mauve"]
    for index, name in enumerate(swatches):
        x, y = 30 + (index % 3)*115, 542 + (index // 3)*78
        draw.rounded_rectangle((x, y, x+100, y+32), radius=4, fill=colors[name])
        draw.text((x, y+38), name, font=small, fill=colors["subtext0"])
        draw.text((x, y+56), colors[name].upper(), font=small, fill=colors["text"])
    draw.rounded_rectangle((400, 80, 1410, 872), radius=12, fill=resolved["background"])
    draw.rectangle((400, 80, 1410, 126), fill=colors["surface0"])
    draw.text((420, 94), "theme.py  +", font=small, fill=colors["text"])
    width = mono.getlength("M")
    for row, spans in enumerate(resolved["lines"]):
        y = 149 + row*27
        draw.text((418, y), f"{row+1:2}", font=mono, fill=colors["overlay1"])
        x = 462
        for span in spans:
            draw.text((x, y), span["text"], font=mono, fill=span["color"])
            x += width*len(span["text"])
    draw.rectangle((400, 833, 1410, 872), fill=colors["surface0"])
    draw.text((420, 845), f"NORMAL    theme.py                               python / {flavour}", font=small, fill=colors["text"])
    draw.text((30, 893), "Photo + palette + Neovim syntax preview", font=small, fill=colors["subtext0"])
    path = directory / "preview.png"
    canvas.save(path)
    return path
