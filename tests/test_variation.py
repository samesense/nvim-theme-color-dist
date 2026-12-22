import json
import re

import pytest
from PIL import Image

from nvim_theme_mcp.generator import generate
from nvim_theme_mcp.preview import ASSETS
from nvim_theme_mcp.variation import choose_candidate, load_history, palette_distance


def palette():
    return dict(re.findall(r'(\w+)\s*=\s*"(#[0-9a-fA-F]{6})"',
        (ASSETS / 'lua/catppuccin/palettes/mocha.lua').read_text()))


def candidate(colors, seed, quality=80, fidelity=80):
    return dict(colors=colors, seed=seed, quality=dict(score=quality, source_fidelity=dict(score=fidelity)))


def test_distance_and_quality_fidelity_guardrails():
    original = palette()
    altered = dict(original, base='#183830', blue='#a0d080', red='#d080d0')
    assert palette_distance(original, original) == 0
    assert palette_distance(original, altered) == pytest.approx(palette_distance(altered, original))
    refs = [dict(job_id='a'*32,options=[dict(mode='dark', colors=original)])]
    same = candidate(original, 1)
    different = candidate(altered, 2, quality=78)
    weak = candidate(dict(altered, base='#ffffff'), 3, quality=40)
    unfaithful = candidate(dict(altered, base='#808080'), 4, fidelity=10)
    chosen, detail = choose_candidate([same,different,weak,unfaithful],refs,'dark')
    assert chosen is different
    assert [c['eligible'] for c in detail['candidates']] == [True,True,False,False]
    assert detail['candidates'][1]['nearest_saved_distance'] > 0
    assert choose_candidate([same,same],refs,'dark')[1]['limited_novelty']


def test_history_replay_validation_and_failed_jobs(tmp_path):
    job_id='a'*32
    folder=tmp_path/job_id
    folder.mkdir()
    (folder/'result.json').write_text(json.dumps(dict(job_id=job_id,options=[dict(mode='dark',colors=palette())])))
    invalid=tmp_path/('c'*32)
    invalid.mkdir()
    (invalid/'result.json').write_text(json.dumps(dict(options=[])))
    assert [j['job_id'] for j in load_history(tmp_path)] == [job_id]
    assert load_history(tmp_path,[]) == []
    assert load_history(tmp_path,[job_id]) == load_history(tmp_path)
    with pytest.raises(ValueError):
        load_history(tmp_path,['../escape'])
    with pytest.raises(ValueError):
        load_history(tmp_path,['b'*32])


@pytest.mark.parametrize('kwargs',[{'seed':-1},{'seed':2**32},{'candidate_count':0},{'candidate_count':9}])
def test_invalid_random_options(kwargs):
    with pytest.raises(ValueError):
        generate(image_base64='',**kwargs)


def test_real_seed_replay_and_distinct_candidates(tmp_path,monkeypatch):
    monkeypatch.setenv('NVIM_THEME_MCP_OUTPUT',str(tmp_path/'jobs'))
    photo=tmp_path/'photo.png'
    image=Image.new('RGB',(90,80))
    image.putdata([(x*255//89,y*255//79,(x+y)*255//168) for y in range(80) for x in range(90)])
    image.save(photo)
    first=generate(image_path=str(photo),seed=20261222,candidate_count=2,history_job_ids=[])
    second=generate(image_path=str(photo),seed=first['seed'],candidate_count=first['candidate_count'],history_job_ids=first['history_job_ids'])
    assert first['seed']==second['seed']
    for a,b in zip(first['options'],second['options']):
        assert a['colors']==b['colors']
        assert a['selection']==b['selection']
        assert a['selection']['distinct_candidate_count']==2
        assert a['text_contrast']>=4.5
        assert a['colors']['mauve']==b['colors']['mauve']
