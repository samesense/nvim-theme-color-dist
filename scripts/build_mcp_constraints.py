"""Rebuild bundled constraints from vendored Catppuccin using upstream analysis."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd
from skimage.color import rgb2lab

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "mcp/nvim_theme_mcp/assets"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        rows = []
        for palette in ("latte", "frappe", "macchiato", "mocha"):
            text = (ASSETS / f"lua/catppuccin/palettes/{palette}.lua").read_text()
            for element, color in re.findall(r'(\w+)\s*=\s*"#([0-9a-fA-F]{6})"', text):
                rgb = np.array([int(color[i:i+2], 16) / 255 for i in (0, 2, 4)])
                lab = rgb2lab(rgb.reshape(1, 1, 3))[0, 0]
                rows.append(dict(palette=palette, element=element, L=lab[0], a=lab[1], b=lab[2]))
        pd.DataFrame(rows).to_csv(out / "colors.csv", index=False)

        def run(script, *args):
            subprocess.run([sys.executable, str(ROOT / "src" / script), *map(str, args)], check=True)

        colors = out / "colors.csv"
        run("compute_deltaL_margins.py", "--colors-csv", colors, "--out", out / "delta.csv")
        run("compute_chroma_by_role.py", "--lab-csv", colors, "--out-csv", out / "chroma.csv", "--summary-csv", out / "summary.csv")
        run("hue_trend.py", colors, out / "hue.csv")
        for script, flag, filename, output_flag in [
            ("compute_element_offsets.py", "--lab-csv", "offsets", "--out-csv"),
            ("compute_accent_separation.py", "--lab-csv", "separation", "--out-csv"),
            ("compute_text_contrast_bands.py", "--colors-csv", "text", "--out"),
            ("compute_accent_text_separation.py", "--colors-csv", "accent", "--out"),
            ("compute_ui_hue_coherence.py", "--colors-csv", "ui", "--out"),
        ]:
            run(script, flag, colors, output_flag, out / f"{filename}.csv")
        run("build_constraints.py", "--cap-colors-csv", colors,
            "--deltal-csv", out / "delta.csv", "--chroma-csv", out / "chroma.csv",
            "--hue-csv", out / "hue.csv", "--element-offsets-csv", out / "offsets.csv",
            "--accent-separation-csv", out / "separation.csv", "--text-contrast-csv", out / "text.csv",
            "--accent-text-sep-csv", out / "accent.csv", "--ui-hue-coherence-csv", out / "ui.csv",
            "--out", ASSETS / "constraints.json")


if __name__ == "__main__":
    main()
