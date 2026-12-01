"""Semantic interaction regression tests: never substitute views, clicks or old aggregates."""
from copy import deepcopy
from decimal import Decimal
import pandas as pd
import pytest
from mori.interaction_metrics import (
    META_INTERACTION_BASIS, meta_interaction_fields, interaction_total,
)
from mori.overview_data import metrics
from mori.overview_tables import result_metric,performance_rows
from mori.overview_benchmarks import benchmark_values
from mori.performance_model import comparative_rows
from mori.dashboard import report_frame


def actions():
    return {'post_reaction':'10','comment':'2','post':'3','onsite_conversion.post_save':'4',
            'post_engagement':'99999','page_engagement':'999999','video_view':'90000',
            'link_click':'3000','photo_view':'1000'}


def row(platform='meta',**updates):
    return dict(account_key=platform,platform=platform,currency='TWD',campaign_id='1',
                campaign_name='互動',campaign_objective='OUTCOME_ENGAGEMENT',adset_id='2',ad_id='3',
                date='2026-10-01',spend=190,conversions=2,impressions=1000,clicks=50,
                channel='META' if platform=='meta' else 'SEARCH',**updates)


def test_only_four_action_components_count_for_both_images_and_videos():
    source=actions()
    fields=meta_interaction_fields(source)
    assert fields['meta_interactions']==19
    assert sum(fields[key] for key in ('interaction_reactions','interaction_comments','interaction_shares','interaction_saves'))==19
    with_video={**source,'video_view':'9999999','video_thruplay_watched_actions':'100000'}
    assert meta_interaction_fields(with_video)==fields
    frame=pd.DataFrame([row(**fields)])
    assert metrics(frame)['engagement']==19
    assert metrics(frame)['cpe']==10
    assert metrics(frame)['bookings']==2 and metrics(frame)['spend']==190


@pytest.mark.parametrize('bad',[None,True,-1,'NaN','Infinity','not-a-count'])
def test_bad_component_is_unknown_not_zero_or_old_engagement(bad):
    fields=meta_interaction_fields({**actions(),'comment':bad})
    assert fields['meta_interactions'] is None
    assert metrics(pd.DataFrame([row(**fields,engagements=99999)]))['cpe'] is None


def test_absent_actions_only_mean_zero_for_a_successful_well_formed_response():
    assert meta_interaction_fields([])['meta_interactions']==0
    assert meta_interaction_fields({})['meta_interactions']==0
    for raw in (None,'bad',[{'value':'5'}],[{'action_type':[]}],
                [{'action_type':'comment','value':'2'},{'action_type':'comment','value':'2'}]):
        assert meta_interaction_fields(raw)['meta_interactions'] is None


def test_legacy_snapshots_recalculate_from_original_actions_without_mutation():
    meta=row(actions_raw=actions(),engagements=99999)
    google=row('google',interactions=500,engagements=600,meta_interactions=999,actions_raw=actions())
    reports=[{'rows':[meta,google]}];original=deepcopy(reports)
    frame=report_frame(reports)
    assert metrics(frame[frame.platform=='meta'])['engagement']==19
    assert metrics(frame[frame.platform=='google'])['engagement'] is None
    assert metrics(frame)['engagement'] is None
    assert 'engagements' not in frame and 'interactions' not in frame
    assert reports==original
    legacy_only=pd.DataFrame([row(engagements=99999)])
    assert interaction_total(legacy_only) is None


def test_four_benefits_use_interactions_even_when_video_optimization_goals_differ():
    fields=meta_interaction_fields(actions())
    frame=pd.DataFrame([row(**fields,optimization_goal='THRUPLAY'),
                        row(**fields,optimization_goal='POST_ENGAGEMENT')])
    m=metrics(frame)
    label,value,cost=result_metric(frame,m,None)
    assert label=='互動次數' and value==38 and cost==10
    result=performance_rows(frame,[],('2026-10-01','2026-10-01'))
    assert result[0]['互動次數']==38
    assert result[0]['心情／按讚次數']==20
    assert result[0]['留言次數']==4 and result[0]['分享次數']==6 and result[0]['收藏次數']==8


def test_google_keeps_clicks_bookings_and_cost_but_has_no_interaction_columns():
    frame=pd.DataFrame([row('google',interactions=999,engagements=999)])
    result=comparative_rows(frame)[0]
    assert not {'互動次數','互動率','互動成本'} & result.keys()
    assert result['點擊數']=='50' and result['平台回報訂位']=='2'
    assert result['花費']==190


def test_historical_averages_reject_old_definition_and_never_include_google():
    entries=[{'id':'a','platform':p,'currency':'TWD','days':2,
              'metrics':{'spend':190,'engagement':19},'units':[(p,'1')]}
             for p in ('meta','google')]
    old={'projects':entries}
    assert benchmark_values(old,'TWD','engagement')==[]
    current={**old,'meta_interaction_basis':META_INTERACTION_BASIS}
    count=benchmark_values(current,'TWD','engagement')
    assert len(count)==1 and count[0]['平台']=='Meta' and count[0]['value']==9.5
    cost=benchmark_values(current,'TWD','cpe')
    assert len(cost)==1 and cost[0]['value']==10


def test_provider_attaches_new_basis_on_daily_model_reads_without_querying_post_engagement():
    from mori.providers import MetaProvider
    provider=MetaProvider({'META_ACCESS_TOKEN':'fixture'})
    calls=[]
    def get(path,params):
        calls.append(params)
        if params.get('fields')=='name,currency,timezone_name':return {'currency':'TWD'}
        return {'data':[{'date_start':'2026-10-01','ad_id':'3','spend':'190',
                         'actions':[{'action_type':k,'value':v} for k,v in actions().items()]}]}
    provider._get=get
    result=provider.fetch({'key':'meta','name':'Fixture','platform':'meta','account_id':'1','meta_action_type':'purchase'},'2026-10-01','2026-10-01')
    assert result['rows'][0]['meta_interactions']==19
    assert 'engagements' not in result['rows'][0]
    assert all('inline_post_engagement' not in p['fields'] for p in calls)


def test_interaction_trend_and_cpe_only_draw_meta_with_the_new_average_basis():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_string("""
import streamlit as st
from mori.overview_home import trend_chart
original=st.vega_lite_chart
st.session_state.specs=[]
def capture(*args,**kwargs):
    st.session_state.specs.append(kwargs['spec'])
    return original(*args,**kwargs)
st.vega_lite_chart=capture
try:
    trend_chart(st.session_state.frame,None,False,benchmarks=st.session_state.history)
finally:
    st.vega_lite_chart=original
""")
    app.session_state['frame']=pd.DataFrame([row(**meta_interaction_fields(actions())),
                                             row('google',interactions=999)])
    app.session_state['history']={'projects':[{'id':'a','platform':'meta','currency':'TWD','days':1,
                'metrics':{'spend':190,'engagement':19},'units':[('meta','1')]}],
                'meta_interaction_basis':META_INTERACTION_BASIS}
    app.run()
    app.selectbox(key='overview_trend_metric').set_value('engagement').run()
    assert not app.exception
    spec=app.session_state['specs'][0]
    assert spec['data']['values']==[{'date':'2026-10-01','value':19.0,'平台':'Meta'}]
    app.selectbox(key='overview_trend_metric').set_value('cpe').run()
    assert not app.exception
    assert app.session_state['specs'][0]['data']['values'][0]['value']==10
