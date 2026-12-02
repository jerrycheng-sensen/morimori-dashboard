import io
from PIL import Image
import pytest
from mori.chart_exports import raster_bytes

SPEC={'data':{'values':[{'date':'2026-06-01','value':10},{'date':'2026-06-02','value':20}]},
      'height':300,'mark':'line','encoding':{'x':{'field':'date','type':'temporal'},'y':{'field':'value','type':'quantitative'}},'title':'廣告花費 · Meta'}

@pytest.mark.parametrize('kind',['PNG','JPG'])
def test_real_rasters_have_correct_format_and_large_size(kind):
    content=raster_bytes(SPEC,kind)
    img=Image.open(io.BytesIO(content))
    assert img.format==('PNG' if kind=='PNG' else 'JPEG')
    assert img.width>=2400 and img.height>=600


def test_svg_raster_and_external_url_rejected():
    svg='<svg xmlns="http://www.w3.org/2000/svg" width="500" height="300"><circle cx="100" cy="100" r="80" fill="#0866FF"/></svg>'
    assert Image.open(io.BytesIO(raster_bytes(svg,'PNG',True))).width==1000
    with pytest.raises(ValueError):raster_bytes({'data':{'url':'https://example.com/private.csv'},'mark':'line'})
