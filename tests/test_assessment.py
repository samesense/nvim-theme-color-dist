import base64
import json
import re

import pytest
from PIL import Image

from nvim_theme_mcp.assessment import assess_potential, assess_quality, contrast
from nvim_theme_mcp.generator import prepare_photo
from nvim_theme_mcp.preview import ASSETS
from nvim_theme_mcp import server


def palette(flavour="mocha"):
    return dict(re.findall(r'(\w+)\s*=\s*"(#[0-9a-fA-F]{6})"',
        (ASSETS / f"lua/catppuccin/palettes/{flavour}.lua").read_text()))


def test_preflight_monochrome_is_limited_and_deterministic():
    image = Image.new("RGB", (80, 80), "white")
    result = assess_potential(image)
    assert result == assess_potential(image)
    assert not result["generated"]
    for option in result["options"]:
        assert option["score"] < 50
        assert option["components"]["accent_cool"] == 0
        assert any("cropping" in note for note in option["notes"])
        assert any("lightness range" in note for note in option["notes"])


def test_quality_exposes_unreadable_text_and_collapsed_accents():
    colors = palette()
    source = Image.new("RGB", (40, 40), colors["base"])
    good = assess_quality(colors, source, "dark")
    broken = dict(colors, text=colors["base"])
    for name in ("red", "peach", "yellow", "green", "teal", "blue", "mauve"):
        broken[name] = colors["red"]
    broken.update(surface0=colors["base"], surface1=colors["base"], surface2=colors["base"])
    bad = assess_quality(broken, source, "dark")
    assert bad["score"] <= 49
    assert bad["score"] < good["score"]
    assert bad["components"]["syntax_separation"] == 0
    assert bad["components"]["ui_layers"] == 0
    assert bad["measurements"]["contrast_ratios"]["text"] == 1
    assert bad["source_fidelity"]["score"] < 50
    assert any("Main text" in note for note in bad["notes"])
    assert contrast("#000000", "#ffffff") == 21


def test_comment_check_uses_actual_resolved_color():
    colors = palette()
    source = Image.new("RGB", (20, 20), "red")
    syntax = {"lines": [[], [], [], [{"color": colors["base"], "text": "# unreadable comment"}]]}
    result = assess_quality(colors, source, "dark", ["blue"], syntax)
    assert result["measurements"]["comment_contrast"] == 1
    assert result["measurements"]["comment_basis"] == "resolved_neovim"
    assert result["source_fidelity"]["fallback_elements"] == ["blue"]


@pytest.mark.parametrize("crop", [[0,0,0,1], [-.1,0,1,1], [0,0,1,2], [0,1,0], [0,0,float('nan'),1]])
def test_invalid_crops(tmp_path, crop):
    path = tmp_path / "source.png"
    Image.new("RGB", (20,20)).save(path)
    with pytest.raises(ValueError, match="crop"):
        prepare_photo(image_path=str(path), crop=crop)


async def test_assessment_only_creates_no_job_and_no_pipeline_calls(tmp_path, monkeypatch):
    import nvim_theme_mcp.generator as generator
    monkeypatch.setenv("NVIM_THEME_MCP_OUTPUT", str(tmp_path / "jobs"))
    def fail(*args, **kwargs):
        raise AssertionError("Assessment must not generate or render")
    monkeypatch.setattr(generator, "run_step", fail)
    monkeypatch.setattr(generator, "render", fail)
    path = tmp_path / "source.png"
    image = Image.new("RGB", (20,20), "white")
    for y in range(20):
        for x in range(10):
            image.putpixel((x,y), (0,0,0))
    image.save(path)
    monkeypatch.setattr(server, "REMOTE", True)
    with pytest.raises(ValueError, match="image_base64"):
        await server.assess_theme_potential(image_path=str(path))
    report = await server.assess_theme_potential(image_base64=base64.b64encode(path.read_bytes()).decode(), crop=[0,0,.5,1])
    assert not report["generated"]
    assert report["crop"] == [0,0,.5,1]
    assert not (tmp_path / "jobs").exists()
    assert prepare_photo(image_path=str(path), crop=[0,0,.5,1]).size == (10,20)


async def test_assess_legacy_job_does_not_modify_files(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIM_THEME_MCP_OUTPUT", str(tmp_path))
    job_id = "a"*32
    job = tmp_path / job_id
    job.mkdir()
    source = job / "source.png"
    Image.new("RGB", (40,40), "gray").save(source)
    manifest = job / "result.json"
    manifest.write_text(json.dumps(dict(job_id=job_id, source_path=str(source), options=[
        dict(mode="dark", colors=palette(), preview_path=str(job / "dark/preview.png"))])))
    original = manifest.read_bytes()
    result = await server.assess_theme_quality(job_id)
    assert result["options"][0]["quality"]["kind"] == "heuristic"
    assert result["options"][0]["quality"]["measurements"]["comment_basis"] == "overlay0_estimate"
    assert manifest.read_bytes() == original
    assert {p.name for p in job.iterdir()} == {"source.png", "result.json"}
