import json

import numpy as np
from PIL import Image

from nvim_theme_mcp.assessment import assess_potential, _distinct_choices
from nvim_theme_mcp.generator import generate, regenerate
from nvim_theme_mcp.variation import assess_novelty
from test_assessment import palette


def test_good_theme_source_can_have_low_variation():
    colors = [palette()[name] for name in ("base","surface1","overlay1","text","red","peach","blue","mauve")]
    image = Image.new('RGB', (len(colors)*16, 64))
    for index, color in enumerate(colors):
        image.paste(color, (index*16,0,index*16+16,64))
    result = assess_potential(image)
    dark = result['options'][0]
    assert dark['score'] >= 75
    assert dark['variation_potential']['score'] < 50
    assert 'accent_bridge' in dark['variation_potential']['measurements']['fixed_roles']
    assert dark['variation_potential']['measurements']['distinct_supported_choices']['accent_bridge'] <= 1
    assert dark['variation_potential']['version'] != result['version']
    assert not result['generated']
    assert result == assess_potential(image)


def test_color_noise_does_not_inflate_choice_count():
    rng = np.random.default_rng(12)
    noise = rng.uniform(-.5,.5,(1000,3)) + [20,0,0]
    assert _distinct_choices(noise,1000)==1
    distinct = np.tile([[20,0,0],[20,30,0],[20,-30,0],[20,0,40]],(250,1))
    assert _distinct_choices(distinct,1000)==4
    assert _distinct_choices(distinct[:1],1000)==0


def test_novelty_without_history_and_same_mode_only():
    colors = palette()
    none = assess_novelty(colors,[],'dark')
    assert none['score'] is None and none['rating']=='unavailable'
    history = [dict(job_id='a'*32,options=[dict(mode='light',colors=colors)])]
    assert assess_novelty(colors,history,'dark')['score'] is None
    history[0]['options'].append(dict(mode='dark',colors=colors))
    same = assess_novelty(colors,history,'dark')
    assert same['score']==0 and same['rating']=='similar'
    assert same['nearest_job_id']=='a'*32
    assert same['reference_palette_count']==1


def test_saved_source_regeneration_preserves_parent_and_crop(tmp_path,monkeypatch):
    root=tmp_path/'jobs'
    monkeypatch.setenv('NVIM_THEME_MCP_OUTPUT',str(root))
    source=tmp_path/'photo.png'
    image=Image.new('RGB',(80,60))
    image.putdata([(x*255//79,y*255//59,(x+y)*255//138) for y in range(60) for x in range(80)])
    image.save(source)
    crop=[.25,0,.75,1]
    parent=generate(image_path=str(source),crop=crop,seed=12,candidate_count=1,history_job_ids=[])
    manifest=root/parent['job_id']/'result.json'
    original=manifest.read_bytes()
    result=regenerate(parent['job_id'],seed=13,candidate_count=1,history_job_ids=[parent['job_id']])
    assert manifest.read_bytes()==original
    assert result['job_id']!=parent['job_id']
    assert result['source_job_id']==parent['job_id']
    assert result['inherited_crop']==crop
    assert result['crop'] is None
    assert Image.open(result['source_path']).size==Image.open(parent['source_path']).size==(40,60)
    for option in result['options']:
        assert option['novelty']['reference_palette_count']==1
        assert option['novelty']['score'] is not None
        assert option['source_fidelity']==option['quality']['source_fidelity']
    assert json.loads((root/result['job_id']/'result.json').read_text())['source_job_id']==parent['job_id']
