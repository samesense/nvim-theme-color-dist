"""Select technically competitive palettes by distance from saved same-mode palettes."""
import json
from pathlib import Path
import re

import numpy as np
from skimage.color import rgb2lab

GROUPS = [(.35, ["base"]), (.20, ["surface0", "surface1", "surface2"]),
          (.10, ["text"]), (.35, ["red", "peach", "yellow", "green", "teal", "blue", "mauve"])]
ROLES = [role for _, group in GROUPS for role in group]


def palette_distance(a, b):
    def labs(palette):
        rgb = [[int(palette[name][i:i+2], 16)/255 for i in (1,3,5)] for name in ROLES]
        return rgb2lab(np.array(rgb).reshape(1,-1,3))[0]
    distances = dict(zip(ROLES, np.linalg.norm(labs(a)-labs(b), axis=1)))
    return float(sum(weight*np.mean([distances[name] for name in group]) for weight, group in GROUPS))


def load_history(root, job_ids=None):
    root = Path(root)
    explicit = job_ids is not None
    if explicit:
        if len(job_ids) > 100 or any(not re.fullmatch(r"[a-f0-9]{32}", value) for value in job_ids):
            raise ValueError("history_job_ids must contain at most 100 valid job IDs.")
        paths = [root / job_id / "result.json" for job_id in sorted(set(job_ids))]
    else:
        paths = sorted(root.glob("*/result.json"), key=lambda p:(p.stat().st_mtime_ns,p.parent.name), reverse=True)[:100]
    jobs = []
    for path in paths:
        try:
            job = json.loads(path.read_text())
            if (job.get("job_id") != path.parent.name or not job.get("options")
                    or not all(all(re.fullmatch(r"#[0-9a-fA-F]{6}", option["colors"][name]) for name in ROLES)
                       for option in job["options"])):
                raise ValueError("Incomplete saved palette")
            jobs.append(job)
        except (OSError, ValueError, KeyError, TypeError):
            if explicit:
                raise ValueError(f"Cannot use comparison job {path.parent.name}.") from None
    return jobs



def assess_novelty(colors, history, mode):
    references = [(job["job_id"], o["colors"]) for job in history for o in job["options"] if o["mode"] == mode]
    comparisons = [(palette_distance(colors, palette), job_id) for job_id, palette in references]
    distance, nearest = min(comparisons, default=(None, None))
    return dict(score=round(min(distance/20, 1)*100) if distance is not None else None,
                out_of=100, rating="unavailable" if distance is None else "similar" if distance < 6 else "moderate" if distance < 12 else "distinct",
                kind="heuristic", version="novelty-v1", calibration="uncalibrated",
                nearest_saved_distance=distance, nearest_job_id=nearest, reference_palette_count=len(references),
                method="Role-weighted mean CIELAB deltaE76 to the nearest same-mode saved theme; 0 distance scores 0, distance >=20 scores 100.",
                limitation="Depends on the comparison library; novelty is independent of quality and source fidelity. No same-mode history means no novelty score.")


def choose_candidate(candidates, history, mode):
    references = [o["colors"] for job in history for o in job["options"] if o["mode"] == mode]
    best_quality = max(c["quality"]["score"] for c in candidates)
    competitive = [c for c in candidates if c["quality"]["score"] >= best_quality-8]
    best_fidelity = max(c["quality"]["source_fidelity"]["score"] for c in competitive)
    eligible = [c for c in competitive if c["quality"]["source_fidelity"]["score"] >= best_fidelity-15]
    summaries = []
    for candidate in candidates:
        novelty = min((palette_distance(candidate["colors"], p) for p in references), default=None)
        summaries.append(dict(seed=candidate["seed"], quality=candidate["quality"]["score"],
                              source_fidelity=candidate["quality"]["source_fidelity"]["score"],
                              nearest_saved_distance=novelty,
                              eligible=any(candidate is c for c in eligible)))
    def key(index):
        c, summary = candidates[index], summaries[index]
        return (summary["nearest_saved_distance"] if references else 0,
                c["quality"]["score"], c["quality"]["source_fidelity"]["score"], -index)
    selected_index = max((i for i,c in enumerate(candidates) if any(c is e for e in eligible)), key=key)
    chosen = candidates[selected_index]
    chosen["source_fidelity"] = chosen["quality"]["source_fidelity"]
    chosen["novelty"] = assess_novelty(chosen["colors"], history, mode)
    unique = len({tuple(c["colors"][name] for name in ROLES) for c in candidates})
    novelty = summaries[selected_index]["nearest_saved_distance"]
    return chosen, dict(method="seeded-top-candidates-v1", selected_index=selected_index,
                        candidates=summaries, distinct_candidate_count=unique,
                        reference_palette_count=len(references), quality_tolerance=8,
                        fidelity_tolerance=15, distance_method="role-weighted mean CIELAB deltaE76",
                        limited_novelty=bool(unique == 1 or (novelty is not None and novelty < 6)))
