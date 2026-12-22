"""Versioned, explainable heuristics; neither taste ratings nor accessibility certification."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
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


def _samples(image, nearest=False):
    copy = image.convert("RGB")
    if nearest:
        copy.thumbnail((128, 128), resample=Image.Resampling.NEAREST)
    else:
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



def _distinct_choices(lab, total_pixels):
    """Coarse perceptual clusters; tiny patches/noise cannot count as extra choices."""
    if not len(lab):
        return 0
    _, inverse = np.unique(np.floor(lab / [8, 10, 10]), axis=0, return_inverse=True)
    counts = np.bincount(inverse)
    centers = np.column_stack([np.bincount(inverse, weights=lab[:, i])/counts for i in range(3)])
    groups = []
    for index in np.argsort(-counts, kind="stable"):
        center, count = centers[index], int(counts[index])
        if groups:
            distances = np.linalg.norm(np.array([g[0] for g in groups])-center, axis=1)
            closest = int(np.argmin(distances))
            if distances[closest] < 12:
                old_center, old_count = groups[closest]
                groups[closest] = ((old_center*old_count+center*count)/(old_count+count), old_count+count)
                continue
        groups.append((center, count))
    return sum(count >= max(2, total_pixels*.002) for _, count in groups)


def _variation_potential(lab, constraints, flavour):
    counts, fixed, notes = {}, [], []
    roles = ["background", "accent_red", "accent_warm", "accent_cool", "accent_bridge"]
    lightness = lab[:, 0]
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
    for role in roles:
        lc, cc, hc = [constraints[k][flavour][role] for k in ("lightness", "chroma", "hue")]
        mask = (lightness >= lc["q10"]-10) & (lightness <= lc["q90"]+10)
        if role.startswith("accent"):
            distance = np.abs((hue-hc["center"]+180) % 360-180)
            mask &= (chroma >= 12) & (distance <= np.clip(hc["width"]/2+20, 30, 90))
        else:
            mask &= chroma <= max(cc["q90"]+10, 25)
        count = _distinct_choices(lab[mask], len(lab))
        if lc["q90"]-lc["q10"] < 1 and cc["q90"]-cc["q10"] < 1 and hc["width"] < 1:
            fixed.append(role)
            count = min(count, 1)
        counts[role] = count
    components = {role: _score(max(0, count-1)/3*100) for role, count in counts.items()}
    background = components["background"]
    accents = float(np.mean([components[role] for role in roles[1:]]))
    score = _score(.5*background+.5*accents)
    if counts["background"] <= 1:
        notes.append("Few distinct supported backgrounds; rerolls may share a similar editor base.")
    if accents < 50:
        notes.append("Limited alternative accent choices; rerolls may reuse similar syntax colors.")
    if fixed:
        notes.append("Current constraint profiles fix these roles: " + ", ".join(fixed) + ".")
    return dict(score=score, out_of=100, rating="high" if score >= 75 else "medium" if score >= 40 else "low",
                kind="heuristic", version="variation-potential-v1", calibration="uncalibrated",
                components=dict(background_choices=background, accent_choices=_score(accents)),
                measurements=dict(distinct_supported_choices=counts, fixed_roles=fixed), notes=notes,
                method="50% background alternatives, 50% mean alternatives across four accent roles; one choice earns zero, four earn full credit. Count coarse CIELAB clusters separated by about deltaE76=12 with >=0.2% image area (minimum two sampled pixels).",
                limitation="Estimates source alternatives within preflight role bands, not the number of feasible final palettes. Does not generate themes or evaluate novelty against saved themes.")


def assess_potential(image):
    rgb, lab = _samples(image)
    _, variation_lab = _samples(image, nearest=True)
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
        options.append(dict(mode=mode, flavour=flavour,
            variation_potential=_variation_potential(variation_lab, constraints, flavour), **_report(score, components,
            dict(role_coverage_percent=coverage, pale_border_percent=round(100*pale_border, 1)), notes)))
    return dict(version=VERSION, report_version="source-report-v2", assessment="source_potential", generated=False,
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
