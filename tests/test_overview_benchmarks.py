from datetime import date
from decimal import Decimal
import pandas as pd
import pytest
from mori.overview_benchmarks import collect_benchmarks,benchmark_values
from mori.overview_finance import finance_config
from mori.overview_presenter import kpi,allocation


def entry(name,spend,bookings,days=10):
    return {'id':name,'name':name,'platform':'meta','currency':'TWD','start':'2026-06-01','end':'2026-06-10','days':days,
       'metrics':{'spend':spend,'bookings':bookings,'clicks':100,'impressions':1000},'units':[(name,'ad','1','2026-06-01')],
       'revenue':bookings*2512.5,'profit':bookings*201}


def test_ratios_are_weighted_and_calendar_daily_means_grow_with_cases():
    snapshot={'projects':[entry('a',100,10),entry('b',900,30)]}
    assert benchmark_values(snapshot,'TWD','cpa')[0]['value']==25
    assert benchmark_values(snapshot,'TWD','spend')[0]['value']==50
    assert benchmark_values(snapshot,'TWD','ctr')[0]['value']==.1
    snapshot['projects'].append(entry('c',200,10))
    assert benchmark_values(snapshot,'TWD','cpa')[0]['value']==24
    assert benchmark_values(snapshot,'TWD','spend')[0]['count']==3
    snapshot['projects'][0]['metrics']['bookings']=None
    assert not benchmark_values(snapshot,'TWD','cpa')


def test_overlap_is_never_double_counted_and_finance_recomputes_after_setting_edits():
    a=entry('a',100,10);b=entry('b',200,20)
    b['units']=a['units']
    assert not benchmark_values({'projects':[a,b]},'TWD','cpa')
    cfg={'overview_economics':{'a':{'margin':'0.10'}}}
    result=benchmark_values({'projects':[a]},'TWD','profit',settings=cfg)
    assert result[0]['value']==251.25


def test_monthly_simple_average_is_explicit_and_missing_months_not_zero():
    cfg=finance_config({'margin_source':'monthly','monthly_margins':{'2026-06':'.06','2026-07':'.10'}})
    assert Decimal(cfg['margin'])==Decimal('.08')
    from mori.core import AppError
    for invalid in [{},{'2026-13':'.08'},{'2026-06':None}]:
        with pytest.raises(AppError):finance_config({'margin_source':'monthly','monthly_margins':invalid})


def test_headlines_round_half_up_without_rounding_inputs_and_platform_rows_are_distinct():
    assert '$1,512' in kpi('淨利',Decimal('1511.5'),'淨利率 8%',monetary=True,integer=True)
    text=allocation(100,300)
    assert 'mori-donut' in text and '25%' in text and '75%' in text
    assert '暫不畫占比' in allocation(None,300)


def test_history_fetches_actual_plan_windows_and_excludes_openings():
    plans=[{'id':'p','group_id':'festival','name':'活動','account_key':'m','start':'2026-06-01','end':'2026-06-10','keyword':'檔期'}]
    cfg={'accounts':[{'key':'m','platform':'meta'}],'projects':plans,
         'project_groups':[{'id':'festival','name':'檔期','category':'檔期'},{'id':'opening','name':'開幕','category':'新店開幕'}]}
    calls=[]
    def fetch(account,start,end,gid):
        calls.append((str(start),str(end),gid))
        return {'account_key':'m','currency':'TWD','rows':[{'account_key':'m','platform':'meta','date':'2026-06-01','currency':'TWD',
            'ad_id':'1','campaign_id':'2','campaign_name':'檔期','spend':100,'conversions':10,'impressions':1000,'clicks':100}]}
    result=collect_benchmarks(cfg,['m'],date(2026,6,5),fetch)
    assert calls==[('2026-06-01','2026-06-05','festival')]
    assert result['projects'][0]['days']==5
    assert benchmark_values(result,'TWD','spend')[0]['value']==20


def test_meta_exact_adset_and_ad_reach_are_not_rejected_for_sharing_campaign(monkeypatch):
    from mori.providers import MetaProvider
    monkeypatch.setattr('mori.meta_names.refresh_names',lambda *args:None)
    provider=MetaProvider({'META_ACCESS_TOKEN':'test'})
    provider._fetch=lambda *args,**kwargs:{'rows':[{'campaign_id':'10','adset_id':'21','ad_id':'31'},{'campaign_id':'10','adset_id':'22','ad_id':'32'}]}
    def get(path,params):
        if 'level' not in params:return {}
        level=params['level']
        if level=='account':data=[{'reach':'150'}]
        elif level=='campaign':data=[{'campaign_id':'10','reach':'150'}]
        else:data=[{'campaign_id':'10','adset_id':a,'ad_id':b,'reach':'100'} for a,b in [('21','31'),('22','32')]]
        return {'data':data}
    provider._get=get
    report=provider.fetch_overview({'key':'m','account_id':'1'},'2026-06-01','2026-06-10')
    assert len([r for r in report['reach_metrics'] if r['scope']=='adset'])==2
    assert len([r for r in report['reach_metrics'] if r['scope']=='ad'])==2
    assert not any('觸及未完整' in w for w in report['overview_warnings'])


def test_daily_reach_requires_exact_units_period_and_signature():
    from mori.overview_loading import daily_reach_for
    frame=pd.DataFrame([{'platform':'meta','account_key':'m','ad_id':'1','date':'2026-06-01'},
                        {'platform':'meta','account_key':'m','ad_id':'1','date':'2026-06-02'}])
    reports=[{'account_key':'m','rows':frame.to_dict('records'),'daily_reach_metrics':[{'ad_ids':['1'],
              'since':'2026-06-01','until':'2026-06-02','values':{'2026-06-01':100,'2026-06-02':120}}]}]
    assert daily_reach_for(frame,reports,('2026-06-01','2026-06-02'))['2026-06-02']==120
    assert daily_reach_for(frame.iloc[[0]],reports,('2026-06-01','2026-06-02')) is None
    assert daily_reach_for(frame,reports,('2026-06-01','2026-06-03')) is None
    assert daily_reach_for(frame.drop(columns='ad_id'),reports,('2026-06-01','2026-06-02')) is None


def test_user_confirmed_after_ad_margin_does_not_subtract_250333_again():
    from mori.overview_finance import scenario
    # Keep the exact revenue as the business scenario input for this check.
    revenue=Decimal('18894234.19')
    cfg={'ticket':str(revenue),'party_size':'1','cancel_rate':'0','margin':'.08','margin_basis':'after_ads'}
    result=scenario(Decimal('250333.20'),1,'google',{**cfg,'vat':'0'})
    assert result['profit']==Decimal('1511538.7352')
    assert '$1,511,539' in kpi('預估淨利',result['profit'],'淨利率 8%',monetary=True,integer=True)
