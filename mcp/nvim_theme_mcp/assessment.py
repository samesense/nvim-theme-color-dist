"""Versioned, explainable heuristics; neither taste ratings nor accessibility certification."""
import json
from pathlib import Path

import numpy as np
from skimage.color import rgb2lab

VERSION = "themeability-v1"
ACCENTS = ["red", "peach", "yellow", "green", "teal", "blue", "mauve"]


def _score(value):
    return round(float(np.clip(value, 0, 100)))


def _report(score, components, measurements, notes):
    return dict(score=_score(score), out_of=100, kind="heuristic", version=VERSION, calibration="uncalibrated",
                rating="strong" if score >= 75 else "workable" if score >= 50 else "needs_work",
                components=components, measurements=measurements, notes=notes,
                limitation="Estimates technical suitability, not aesthetic taste. No color-vision simulation or accessibility certification.")


def _samples(image):
    copy = image.convert("RGB")
    copy.thumbnail((128, 128))
    rgb = np.asarray(copy, dtype=float) / 255
    return rgb, rgb2lab(rgb).reshape(-1, 3)


def _hex_lab(colors):
    rgb = np.array([[int(color[i:i+2], 16)/255 for i in (1, 3, 5)] for color in colors])
    return rgb2lab(rgb.reshape(1, -1, 3))[0]


def contrast(a, b):
    def lum(color):
        rgb = np.array([int(color[i:i+2], 16)/255 for i in (1, 3, 5)])
        linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb+.055)/1.055)**2.4)
        return float(linear @ np.array([.2126, .7152, .0722]))
    lo, hi = sorted([lum(a), lum(b)])
    return (hi+.05)/(lo+.05)


def assess_potential(image):
    rgb, lab = _samples(image)
    lightness = lab[:, 0]
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
    constraints = json.loads((Path(__file__).parent / "assets/constraints.json").read_text())["constraints"]
    weights = dict(background=.2, surface=.1, overlay=.1, text=.2,
                   accent_red=.1, accent_warm=.1, accent_cool=.1, accent_bridge=.1)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    border_lab = rgb2lab(border.reshape(1, -1, 3))[0]
    pale_border = float(np.mean((border_lab[:, 0] > 75) & (np.hypot(border_lab[:, 1], border_lab[:, 2]) < 15)))
    options = []
    for mode, flavour in (("dark", "mocha"), ("light", "latte")):
        components, coverage, notes = {}, {}, []
        for role in weights:
            lc = constraints["lightness"][flavour][role]
            cc = constraints["chroma"][flavour][role]
            mask = (lightness >= lc["q10"]-10) & (lightness <= lc["q90"]+10)
            if role.startswith("accent"):
                hc = constraints["hue"][flavour][role]
                distance = np.abs((hue-hc["center"]+180) % 360-180)
                mask &= (chroma >= 12) & (distance <= np.clip(hc["width"]/2+20, 30, 90))
            else:
                mask &= chroma <= max(cc["q90"]+10, 25)
            fraction = float(np.mean(mask))
            coverage[role] = round(fraction*100, 2)
            components[role] = _score(fraction/.02*100)
            if fraction < .002:
                notes.append(f"Little direct support for {role}; this role may need color adjustment or synthesis.")
        if pale_border >= .65:
            notes.append("A mostly pale, neutral border may be surrounding background. Consider cropping to the intended artwork.")
        if np.percentile(lightness, 95)-np.percentile(lightness, 5) < 25:
            notes.append("Limited lightness range; stronger text/background separation will require adjustment.")
        score = sum(components[role]*weight for role, weight in weights.items())
        options.append(dict(mode=mode, flavour=flavour, **_report(score, components,
            dict(role_coverage_percent=coverage, pale_border_percent=round(100*pale_border, 1)), notes)))
    return dict(version=VERSION, assessment="source_potential", generated=False,
                recommended_mode=max(options, key=lambda option: option["score"])["mode"] if abs(options[0]["score"]-options[1]["score"]) >= 5 else "either",
                options=options,
                method="Area-weighted 128px sample; learned Catppuccin role bands. Each role saturates at 2% source coverage; accents require Lab chroma >=12. This predicts direct role support, not guaranteed generation results.")


def assess_quality(colors, image, mode, fallback_elements=(), syntax=None):
    _, source_lab = _samples(image)
    names = list(colors)
    lab = _hex_lab([colors[name] for name in names])
    by_name = dict(zip(names, lab))
    ratios = {name: contrast(colors["base"], colors[name])
              for name in ["text", "subtext0", "subtext1", *ACCENTS]}
    # Use actual resolved comment highlights when a Neovim preview is available.
    comment_colors = {span["color"] for span in syntax["lines"][3] if span["text"].strip()} if syntax else {colors["overlay0"]}
    comment_ratio = min(contrast(colors["base"], color) for color in comment_colors)
    text_score = min(ratios["text"]/4.5, 1)
    secondary = np.mean([min(ratios[name]/4.5, 1) for name in ("subtext0", "subtext1")])
    accent_readability = np.mean([min(ratios[name]/4.5, 1) for name in ACCENTS])
    readability = _score(100*(.5*text_score+.15*secondary+.15*min(comment_ratio/3, 1)+.2*accent_readability))
    pairs = [(a, b, float(np.linalg.norm(by_name[a]-by_name[b])))
             for i, a in enumerate(ACCENTS) for b in ACCENTS[i+1:]]
    separation = _score(np.mean([min(delta/18, 1) for _, _, delta in pairs])*100)
    layers = ["base", "surface0", "surface1", "surface2"]
    gaps = np.diff([by_name[name][0] for name in layers]) * (1 if mode == "dark" else -1)
    ui = _score(np.mean(np.clip(gaps/5, 0, 1))*100)
    distances = np.linalg.norm(lab[:, None, :]-source_lab[None, :, :], axis=2).min(axis=1)
    source_distances = {name: round(float(distance), 1) for name, distance in zip(names, distances)}
    weak_pairs = [dict(roles=[a,b], delta_e76=round(delta, 1)) for a,b,delta in pairs if delta < 12]
    notes = []
    if ratios["text"] < 4.5:
        notes.append("Main text/base contrast is below the 4.5:1 target.")
    if comment_ratio < 3:
        notes.append("Comment/base contrast is below the 3:1 heuristic target.")
    if weak_pairs:
        notes.append("Some syntax accents are perceptually similar; inspect the listed role pairs.")
    if np.any(gaps <= 0):
        notes.append("Some UI surfaces have reversed or identical lightness ordering.")
    adjusted = [name for name, distance in source_distances.items() if distance > 12]
    if adjusted:
        notes.append("Some output colors differ substantially from the sampled source; see source_fidelity.")
    score = .45*readability+.35*separation+.2*ui
    if ratios["text"] < 4.5:
        score = min(score, 49)  # Do not let other components mask unreadable main text.
    report = _report(score, dict(readability=readability, syntax_separation=separation, ui_layers=ui),
        dict(contrast_ratios={name: round(value, 2) for name, value in ratios.items()}, comment_contrast=round(comment_ratio, 2),
             similar_accent_pairs=weak_pairs, signed_ui_lightness_gaps=[round(float(x), 1) for x in gaps],
             comment_basis="resolved_neovim" if syntax else "overlay0_estimate"), notes)
    report["source_fidelity"] = dict(score=_score(100*np.mean(distances <= 12)),
        nearest_source_delta_e76=source_distances, substantially_adjusted_elements=adjusted,
        fallback_elements=list(fallback_elements),
        explanation="Nearest sampled source-color distance, not exact synthesis provenance. A close color may still have been synthesized. Fidelity is separate from usability.")
    report["method"] = "45% readability, 35% accent separation, 20% ordered UI lightness gaps. Uses sRGB contrast and CIELAB Euclidean distance; no color-vision simulation."
    return report
