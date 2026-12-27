"""Denominator audit of AI job posting shares. No credential or API key required."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COUNTRIES = ['AU', 'CA', 'DE', 'FR', 'GB', 'IE', 'IT', 'NL', 'US']
NAMES = {'AU':'Australia','CA':'Canada','DE':'Germany','FR':'France','GB':'United Kingdom', 'IE':'Ireland','IT':'Italy','NL':'Netherlands','US':'United States'}
AI_SHA = 'b4c8b821c786ff2b2f567a96651da83ec8f549aa'
JPI_SHA = '783e77fd9dde68e3144043dbc051fd327e05fe4c'
AI_URL = f'https://raw.githubusercontent.com/hiring-lab/ai-tracker/{AI_SHA}/AI_posting.csv'
JPI_URL = f'https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/{JPI_SHA}'
SOURCES = {'AI_posting.csv': AI_URL, **{f'aggregate_job_postings_{c}.csv': f'{JPI_URL}/{c}/aggregate_job_postings_{c}.csv' for c in COUNTRIES}}
ANALYSIS_END = '2026-11-30'
ANALYSIS_START = '2020-02-01'
BASE_MONTH = '2022-11'
PRIMARY_START = '2025-11'
PRIMARY_END = '2026-11'


def load_raw(force=False):
    """Retrieve data at immutable commit hashes, caching locally (not redistributed)."""
    cache = ROOT / '.raw_cache'
    cache.mkdir(exist_ok=True)
    def fetch(pair):
        name, url = pair
        path = cache / name
        if force or not path.exists():
            request = urllib.request.Request(url, headers={'User-Agent': 'AI-Hiring-Denominator-Audit/1.0'})
            with urllib.request.urlopen(request, timeout=60) as res:
                content = res.read()
            path.write_bytes(content)
        content = path.read_bytes()
        return name, pd.read_csv(io.BytesIO(content)), dict(file=name,url=url,sha256=hashlib.sha256(content).hexdigest(),bytes=len(content))
    with ThreadPoolExecutor(max_workers=5) as p:
        retrieved = list(p.map(fetch, SOURCES.items()))
    raw = {name: frame for name, frame, _ in retrieved}
    manifest = [meta for _, _, meta in retrieved]
    return raw, manifest


def daily_panel(raw):
    ai = raw['AI_posting.csv'].copy()
    ai = ai.rename(columns={'AI_share_postings':'ai_share_pct'})
    ai['date'] = pd.to_datetime(ai['date'])
    jpi = pd.concat([raw[f'aggregate_job_postings_{c}.csv'] for c in COUNTRIES], ignore_index=True)
    jpi = jpi[jpi['variable'].eq('total postings')].copy()
    jpi['date'] = pd.to_datetime(jpi['date'])
    jpi = jpi.rename(columns={'indeed_job_postings_index_SA':'jpi_sa','indeed_job_postings_index_NSA':'jpi_nsa'})
    keys = ['jobcountry','date']
    assert not ai.duplicated(keys).any(), 'Duplicate AI country-days'
    assert not jpi.duplicated(keys).any(), 'Duplicate JPI country-days'
    p = ai.merge(jpi[keys+['jpi_sa','jpi_nsa']],on=keys,how='inner',validate='one_to_one')
    p = p.loc[p.jobcountry.isin(COUNTRIES) & p.date.between(ANALYSIS_START,ANALYSIS_END)].copy()
    p['country'] = p.jobcountry
    p = p[['country','date','ai_share_pct','jpi_nsa','jpi_sa']].sort_values(['country','date']).reset_index(drop=True)
    assert p[['ai_share_pct','jpi_nsa','jpi_sa']].notna().all().all(), 'Missing value in common panel'
    assert (p.ai_share_pct.gt(0)&p.ai_share_pct.lt(100)&p.jpi_nsa.gt(0)&p.jpi_sa.gt(0)).all()
    expected = pd.date_range(ANALYSIS_START,ANALYSIS_END,freq='D')
    assert (p.groupby('country').date.size() == len(expected)).all()
    assert len(p) == len(expected)*len(COUNTRIES)
    for country, group in p.groupby('country'):
        assert np.array_equal(group.date.values,expected.values), country
    # Proxy, not counts. Index scale JPI base =100 and s in percent.
    p['ai_product_nsa'] = p.ai_share_pct/100*p.jpi_nsa
    p['ai_product_sa'] = p.ai_share_pct/100*p.jpi_sa
    p['non_ai_product_nsa'] = (1-p.ai_share_pct/100)*p.jpi_nsa
    return p


def monthly_panel(daily):
    """Main estimator: ratio-of-monthly-proxies; keep alternatives separate."""
    d = daily.copy()
    d['month'] = d.date.dt.to_period('M').astype(str)
    p = d.groupby(['country','month'],as_index=False).agg(
        days=('date','size'), share_pct=('ai_share_pct','mean'), jpi=('jpi_nsa','mean'), jpi_sa=('jpi_sa','mean'),
        avg_daily_product=('ai_product_nsa','mean'), avg_daily_product_sa=('ai_product_sa','mean'))
    # Full months for every country (2020 leap Feb begins on first).
    expected = pd.PeriodIndex(p.month,freq='M').days_in_month
    assert (p.days == expected).all(), 'Incomplete months: never extrapolate'
    p['proxy'] = p.share_pct/100 * p.jpi
    p['proxy_sa'] = p.share_pct/100 * p.jpi_sa
    p['non_ai_proxy'] = (1-p.share_pct/100)*p.jpi
    assert np.allclose(p.proxy+p.non_ai_proxy,p.jpi,rtol=1e-12,atol=1e-12)
    base = p[p.month.eq(BASE_MONTH)].set_index('country')
    for col in ['share_pct','jpi','proxy','non_ai_proxy']:
        p[f'{col}_rebased'] = 100*p[col]/p.country.map(base[col])
    return p


def decomposition(panel: pd.DataFrame,start: str,end: str):
    """Country-level finite-change accounting; log identity is exact for the proxy."""
    a = panel[panel.month.eq(start)].set_index('country').sort_index()
    b = panel[panel.month.eq(end)].set_index('country').sort_index()
    assert list(a.index)==COUNTRIES and list(b.index)==COUNTRIES
    z = pd.DataFrame(index=a.index)
    z['start_month'],z['end_month'] = start,end
    z['share_start_pct'],z['share_end_pct'] = a.share_pct,b.share_pct
    z['share_change_pp'] = b.share_pct-a.share_pct
    z['jpi_start'],z['jpi_end'] = a.jpi,b.jpi
    z['share_growth_pct'] = 100*(b.share_pct/a.share_pct-1)
    z['jpi_growth_pct'] = 100*(b.jpi/a.jpi-1)
    z['ai_proxy_growth_pct'] = 100*(b.proxy/a.proxy-1)
    z['non_ai_proxy_growth_pct'] = 100*(b.non_ai_proxy/a.non_ai_proxy-1)
    z['share_log_change'] = np.log(b.share_pct/a.share_pct)
    z['numerator_log_change'] = np.log(b.proxy/a.proxy)
    z['denominator_log_change'] = -np.log(b.jpi/a.jpi)
    z['constant_ai_volume_share_pct'] = a.share_pct*a.jpi/b.jpi
    z['actual_minus_constant_volume_pp'] = b.share_pct-z.constant_ai_volume_share_pct
    z['constant_share_proxy'] = a.share_pct/100*b.jpi
    z['actual_proxy'] = b.proxy
    # Misclassification threshold: if baseline keyword proxy is all demand, this
    # share of the endpoint proxy would have to be disclosure-only to erase growth.
    z['current_non_demand_threshold_pct'] = 100*(1-a.proxy/b.proxy)
    z['proxy_above_constant_share_pct'] = 100*(z.actual_proxy/z.constant_share_proxy-1)
    z['ai_proxy_growth_sa_pct'] = 100*(b.proxy_sa/a.proxy_sa-1)
    z['ai_proxy_growth_avg_daily_pct'] = 100*(b.avg_daily_product/a.avg_daily_product-1)
    z['ai_proxy_growth_avg_daily_sa_pct'] = 100*(b.avg_daily_product_sa/a.avg_daily_product_sa-1)
    # Country-specific sign classification; no weights, no causal labels.
    z['classification'] = np.select(
        [z.share_growth_pct.gt(0)&z.ai_proxy_growth_pct.le(0), z.share_growth_pct.gt(0)&z.jpi_growth_pct.lt(0)&z.ai_proxy_growth_pct.gt(0),z.share_growth_pct.gt(0)&z.jpi_growth_pct.ge(0)&z.ai_proxy_growth_pct.gt(0), z.share_growth_pct.le(0)&z.ai_proxy_growth_pct.gt(0)],
        ['share up, proxy not up','share up, proxy up, total down','share up, proxy up, total flat/up','share not up, proxy up'],default='share and proxy not up')
    assert np.allclose(z.share_log_change,z.numerator_log_change+z.denominator_log_change,atol=1e-12)
    assert np.array_equal(z.actual_minus_constant_volume_pp.gt(0).values,z.ai_proxy_growth_pct.gt(0).values)
    return z.reset_index()


def monthly_index_blocks(p):
    """Every month t versus t−12; non-overlapping endpoint comparisons also in horizons."""
    out=[]
    months=sorted(p.month.unique())
    for i in range(12,len(months)):
        out.append(decomposition(p,months[i-12],months[i]))
    return pd.concat(out,ignore_index=True)


def summarize(p,yy):
    horizons=[('2025-11','2026-11','Primary year-on-year'),('2024-11','2026-11','Two-year horizon'),('2022-11','2026-11','ChatGPT launch-month anchor'),('2021-11','2022-11','Pre-launch comparison'),('2020-11','2021-11','Pandemic recovery comparison')]
    hs=[]
    for start,end,label in horizons:
        q=decomposition(p,start,end)
        q.insert(0,'horizon',label)
        hs.append(q)
    all_h=pd.concat(hs,ignore_index=True)
    main=all_h.iloc[:len(COUNTRIES)].copy()
    robust=[]
    for label,q in all_h.groupby('horizon',sort=False):
        for c in ['ai_proxy_growth_pct','ai_proxy_growth_sa_pct','ai_proxy_growth_avg_daily_pct','ai_proxy_growth_avg_daily_sa_pct']:
            robust.append(dict(horizon=label,measure=c,countries=len(q),proxy_positive=int(q[c].gt(0).sum()),median_proxy_growth_pct=q[c].median(),min_proxy_growth_pct=q[c].min(),max_proxy_growth_pct=q[c].max(),share_rising=int(q.share_growth_pct.gt(0).sum())))
    for offset in range(0,3):
        end=(pd.Period(PRIMARY_END,freq='M')-offset).strftime('%Y-%m')
        start=(pd.Period(end,freq='M')-12).strftime('%Y-%m')
        q=decomposition(p,start,end)
        robust.append(dict(horizon=f'Endpoint shift -{offset} months',measure='ai_proxy_growth_pct',countries=len(q),proxy_positive=int(q.ai_proxy_growth_pct.gt(0).sum()),median_proxy_growth_pct=q.ai_proxy_growth_pct.median(),min_proxy_growth_pct=q.ai_proxy_growth_pct.min(),max_proxy_growth_pct=q.ai_proxy_growth_pct.max(),share_rising=int(q.share_growth_pct.gt(0).sum())))
    for drop in COUNTRIES:
        q=main[main.country.ne(drop)]
        robust.append(dict(horizon=f'Primary excluding {drop}',measure='ai_proxy_growth_pct',countries=len(q),proxy_positive=int(q.ai_proxy_growth_pct.gt(0).sum()),median_proxy_growth_pct=q.ai_proxy_growth_pct.median(),min_proxy_growth_pct=q.ai_proxy_growth_pct.min(),max_proxy_growth_pct=q.ai_proxy_growth_pct.max(),share_rising=int(q.share_growth_pct.gt(0).sum())))
    return main, all_h, pd.DataFrame(robust)


def policy_diagnostic(panel):
    """Descriptive timing diagnostic around Ontario's 2026-01-01 disclosure rule.

    Canada is not an Ontario-specific treated sample; peers are a descriptive
    benchmark, not an identified control group. No causal coefficient or p-value.
    """
    wide = panel.pivot(index='month', columns='country', values='share_pct').sort_index()
    monthly_change = 100*np.log(wide/wide.shift(1))
    peers = [c for c in COUNTRIES if c!='CA']
    q = pd.DataFrame(index=wide.index)
    q['canada_share_pct'] = wide['CA']
    q['peer_median_share_pct'] = wide[peers].median(axis=1)
    q['canada_mom_log_points'] = monthly_change['CA']
    q['peer_median_mom_log_points'] = monthly_change[peers].median(axis=1)
    q['canada_excess_mom_log_points'] = q.canada_mom_log_points-q.peer_median_mom_log_points
    q['one_month_change_rank_abs_prior'] = np.nan
    q['is_prior_january'] = [m.endswith('-01') and m<'2026-01' for m in q.index]
    # A descriptive rank: how many earlier months have at least as large an
    # absolute excess change? Adjacent months are dependent, so not a p-value.
    actual = q.loc['2026-01','canada_excess_mom_log_points']
    prior = q.loc[:'2025-12','canada_excess_mom_log_points'].dropna()
    q.loc['2026-01','one_month_change_rank_abs_prior'] = int((prior.abs()>=abs(actual)).sum())
    return q.reset_index(), int(len(prior)), int((prior.abs()>=abs(actual)).sum())


def contamination_sensitivity(main):
    """Endpoint-only illustrative non-demand fractions; baseline assumed zero.

    Sensitivity, not a correction: actual fraction and baseline unknown.
    """
    rows=[]
    for q in [0.,.1,.2,.3,.4,.5,.6,.7]:
        adjusted=100*((1+main.ai_proxy_growth_pct/100)*(1-q)-1)
        for country, growth, threshold in zip(main.country,adjusted,main.current_non_demand_threshold_pct):
            rows.append({'country':country,'endpoint_non_demand_pct':q*100,'baseline_non_demand_pct':0,'adjusted_proxy_growth_pct':growth,'threshold_pct':threshold})
    return pd.DataFrame(rows)


def charts(panel,main,yy,policy):
    os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mpl-cache'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib as mpl
    mpl.rcParams.update({'font.family':'DejaVu Sans','figure.facecolor':'#ffffff','axes.facecolor':'#ffffff','axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#cbd5e1','axes.labelcolor':'#334155','xtick.color':'#475569','ytick.color':'#475569','font.size':10,'axes.titleweight':'semibold','svg.fonttype':'none','svg.hashsalt':'ai-hiring-denominator-audit'})
    navy='#19374a'; teal='#168c83'; amber='#df8f36'; muted='#94a3b8'; ink='#172b3b'; red='#b64b44'
    output=ROOT/'figures'; output.mkdir(exist_ok=True)
    def save(fig,name):
        for ext in ['svg','png']:
            fig.savefig(output/f'{name}.{ext}',dpi=180,bbox_inches='tight',facecolor='white',metadata={'Date':None} if ext=='svg' else {'Software':'AI hiring denominator audit'})
        plt.close(fig)
    def footer(fig, text): fig.text(.01,.015,text,fontsize=8,color='#64748b')
    # Chart 1: share and proxy trajectories, equal-country median, not pooled.
    d=panel.copy(); d['timestamp']=pd.to_datetime(d.month+'-01');
    med=d.groupby('timestamp').agg(share=('share_pct_rebased','median'),ai=('proxy_rebased','median'),total=('jpi_rebased','median'),non=('non_ai_proxy_rebased','median'))
    fig,ax=plt.subplots(figsize=(10.2,5.3)); fig.subplots_adjust(bottom=.18,left=.10,right=.94,top=.84)
    for col,c,lw,label in [('share',amber,2.8,'AI keyword share'),('ai',teal,3.0,'AI posting-volume proxy'),('total',navy,2,'All postings (NSA)'),('non',muted,1.7,'Non-AI posting-volume proxy')]: ax.plot(med.index,med[col],color=c,lw=lw,label=label)
    ax.axvline(pd.Timestamp('2022-11-01'),color='#9ca3af',linestyle='--',lw=1);ax.axhline(100,color='#cbd5e1',lw=.8)
    ax.set_ylabel('Index (Nov 2022 = 100)'); ax.grid(axis='y',alpha=.20); ax.legend(loc='upper left',frameon=False,ncol=2)
    ax.set_title('AI share and posting demand diverge',loc='left',fontsize=16,pad=28,color=ink); ax.text(0,1.03,'Monthly equal-country medians of separately rebased series | 9 markets',transform=ax.transAxes,color='#526579',fontsize=10)
    footer(fig,'Source: Indeed Hiring Lab (CC BY 4.0), pinned releases; author computations. Medians are not pooled totals.');save(fig,'01_median_trajectories')
    # Chart 2: exact signed log components; sum marker.
    q=main.sort_values('share_log_change'); y=np.arange(len(q)); A=100*q.numerator_log_change.to_numpy(); B=100*q.denominator_log_change.to_numpy(); S=A+B
    fig,ax=plt.subplots(figsize=(10.2,5.8)); fig.subplots_adjust(bottom=.17,left=.19,right=.93,top=.84)
    # separate bars, not stacked because sign can differ: common zero and exact sum markers.
    ax.barh(y-.17,A,height=.30,color=teal,label='AI posting-volume proxy change');ax.barh(y+.17,B,height=.30,color=amber,label='Inverse total-posting change')
    ax.scatter(S,y,s=33,color=ink,label='Observed AI share change (sum)',zorder=4,marker='D')
    ax.axvline(0,color='#94a3b8',lw=.9);ax.set_yticks(y,[NAMES[c] for c in q.country]);ax.set_xlabel('100 × log change (log-points, not percentage points)'); ax.grid(axis='x',alpha=.17)
    ax.set_title('Where did the AI share increase come from?',loc='left',fontsize=15,pad=27,color=ink); ax.text(0,1.026,'November 2025 to November 2026 | exact accounting on the proxy',transform=ax.transAxes,color='#526579')
    ax.legend(loc='lower right',frameon=False,fontsize=9)
    footer(fig,'Source: Indeed Hiring Lab (CC BY 4.0) and author computations. Bars are accounting terms, not causal effects.');save(fig,'02_log_decomposition')
    # Chart 3: actual share vs constant AI proxy no-expansion counterfactual, country-specific.
    q=main.sort_values('share_end_pct');y=np.arange(len(q));fig,ax=plt.subplots(figsize=(9.7,5.6));fig.subplots_adjust(bottom=.17,left=.19,right=.94,top=.84)
    for i,(_,r) in enumerate(q.iterrows()): ax.plot([r.constant_ai_volume_share_pct,r.share_end_pct],[i,i],color='#b7c7c9',lw=2,zorder=1)
    ax.scatter(q.constant_ai_volume_share_pct,y,color=amber,s=58,label='Constant AI-volume proxy counterfactual');ax.scatter(q.share_end_pct,y,color=teal,s=58,label='Observed share, Nov 2026')
    ax.set_yticks(y,[NAMES[c] for c in q.country]);ax.set_xlabel('Share of postings mentioning AI (%)');ax.grid(axis='x',alpha=.17);ax.legend(loc='lower right',frameon=False,fontsize=9)
    ax.set_title('Would denominator movement alone explain the surge?',loc='left',fontsize=14,pad=27,color=ink);ax.text(0,1.03,'Hold each country’s Nov 2025 AI posting proxy fixed, allow total postings to move',transform=ax.transAxes,color='#526579',fontsize=10)
    footer(fig,'Source: Indeed Hiring Lab (CC BY 4.0), author accounting. The counterfactual is arithmetic, not a forecast.');save(fig,'03_constant_numerator')
    # Chart 4: regime classification over 12m comparisons.
    d=yy.copy();d['share_up']=d.share_growth_pct.gt(0);d['proxy_up_given_share']=d.share_up&d.ai_proxy_growth_pct.gt(0);d['share_only']=d.share_up&d.ai_proxy_growth_pct.le(0)
    d=d.groupby('end_month')[['share_up','proxy_up_given_share','share_only']].sum(); t=pd.to_datetime(d.index+'-01');fig,ax=plt.subplots(figsize=(10.2,4.8));fig.subplots_adjust(bottom=.18,left=.1,right=.94,top=.82)
    ax.stackplot(t,d.proxy_up_given_share,d.share_only,labels=['Share rises + proxy rises','Share rises, proxy not rising'],colors=[teal,amber],alpha=.85);ax.set_ylim(0,9.1);ax.set_yticks(range(0,10,1));ax.set_ylabel('Markets (out of 9)');ax.grid(axis='y',alpha=.15)
    ax.axvline(pd.Timestamp('2022-11-01'),color='#475569',linestyle='--',lw=1); ax.legend(loc='upper left',frameon=False,fontsize=9);ax.set_title('A rising share does not always mean rising AI demand',loc='left',fontsize=15,pad=27,color=ink);ax.text(0,1.03,'Rolling year-over-year endpoint audit | counts of markets; overlapping comparisons',transform=ax.transAxes,color='#526579')
    footer(fig,'Source: Indeed Hiring Lab (CC BY 4.0) and author computations; overlapping 12-month contrasts are descriptive.');save(fig,'04_rolling_classification')
    # Chart 5: policy/measurement timing and non-demand thresholds.
    policy=policy[policy.month.ge('2025-01')].copy(); t=pd.to_datetime(policy.month+'-01')
    fig,(ax,ax2)=plt.subplots(2,1,figsize=(10.2,7.0),sharex=False,gridspec_kw={'height_ratios':[1,1]});fig.subplots_adjust(bottom=.11,left=.14,right=.95,top=.86,hspace=.65)
    ax.plot(t,policy.canada_share_pct,color=navy,lw=2.8,label='Canada');ax.plot(t,policy.peer_median_share_pct,color=teal,lw=2.5,label='Median of other 8 markets');ax.axvline(pd.Timestamp('2026-01-01'),color=amber,ls='--',lw=1.4)
    ax.set_ylabel('AI keyword share (%)');ax.grid(axis='y',alpha=.18);ax.legend(frameon=False,loc='upper left',ncol=2);ax.text(pd.Timestamp('2026-01-01'),ax.get_ylim()[1]*.70,'Ontario disclosure rule',rotation=90,va='top',ha='right',fontsize=9,color='#a65a1d');ax.set_title('A. Canadian divergence begins before the law takes effect',loc='left',fontsize=12,color=ink)
    q=main.sort_values('current_non_demand_threshold_pct');y=np.arange(len(q));colors=[amber if c=='CA' else teal for c in q.country]; ax2.barh(y,q.current_non_demand_threshold_pct,color=colors,height=.65);ax2.set_yticks(y,[NAMES[c] for c in q.country]);ax2.set_xlabel('Endpoint share of tagged proxy that would erase growth (%)');ax2.set_xlim(0,80);ax2.grid(axis='x',alpha=.18)
    for i,v in enumerate(q.current_non_demand_threshold_pct):ax2.text(v+.8,i,f'{v:.1f}%',va='center',fontsize=8,color=ink)
    ax2.set_title('B. How much endpoint-only contamination would overturn the result?',loc='left',fontsize=11.5,color=ink,pad=12)
    fig.suptitle('A second risk: regulation changes what keywords measure',x=.095,ha='left',fontsize=16,color=ink,fontweight='semibold');footer(fig,'Sources: Indeed Hiring Lab (CC BY 4.0); Ontario ESA / O. Reg. 476/24. Thresholds are hypothetical; no estimated contamination.');save(fig,'05_measurement_regime')


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--refresh',action='store_true',help='download the immutable upstream data again');cli.add_argument('--no-plots',action='store_true');args=cli.parse_args(argv)
    raw,manifest=load_raw(args.refresh);daily=daily_panel(raw);monthly=monthly_panel(daily);yy=monthly_index_blocks(monthly);primary,horizons,robust=summarize(monthly,yy);policy,prior_months,extreme_prior=policy_diagnostic(monthly);sensitivity=contamination_sensitivity(primary)
    (ROOT/'data').mkdir(exist_ok=True);(ROOT/'results').mkdir(exist_ok=True)
    (ROOT/'data'/'source_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    monthly.to_csv(ROOT/'data'/'monthly_panel.csv',index=False,float_format='%.10f')
    for name,q in [('primary_decomposition',primary),('horizons',horizons),('robustness',robust),('rolling_yoy',yy),('policy_timing',policy),('contamination_sensitivity',sensitivity)]:q.to_csv(ROOT/'results'/f'{name}.csv',index=False,float_format='%.10f')
    share_up=yy.share_growth_pct.gt(0); proxy_up=yy.ai_proxy_growth_pct.gt(0); both=share_up&proxy_up
    vals=dict(daily_rows=len(daily),monthly_rows=len(monthly),countries=len(COUNTRIES),months=monthly.month.nunique(),first_month=monthly.month.min(),last_month=monthly.month.max(),primary_share_up=int(primary.share_growth_pct.gt(0).sum()),primary_proxy_up=int(primary.ai_proxy_growth_pct.gt(0).sum()),primary_denominator_down=int(primary.jpi_growth_pct.lt(0).sum()),rolling_contrasts=len(yy),rolling_share_up=int(share_up.sum()),rolling_share_up_proxy_not_up=int((share_up&~proxy_up).sum()),rolling_share_up_proxy_up=int(both.sum()),primary_median_share_growth=float(primary.share_growth_pct.median()),primary_median_proxy_growth=float(primary.ai_proxy_growth_pct.median()),primary_median_total_growth=float(primary.jpi_growth_pct.median()),primary_median_non_ai_growth=float(primary.non_ai_proxy_growth_pct.median()),primary_median_share_pp=float(primary.share_change_pp.median()),policy_prior_months=prior_months,policy_prior_months_as_extreme=extreme_prior,policy_jan_excess_log_points=float(policy.loc[policy.month.eq('2026-01'),'canada_excess_mom_log_points'].iloc[0]),primary_non_canada_median_proxy_growth=float(primary.loc[primary.country.ne('CA'),'ai_proxy_growth_pct'].median()),primary_threshold_median=float(primary.current_non_demand_threshold_pct.median()))
    (ROOT/'results'/'summary.json').write_text(json.dumps(vals,indent=2)+'\n',encoding='utf-8')
    if not args.no_plots: charts(monthly,primary,yy,policy)
    print(json.dumps(vals,indent=2));print(primary[['country','share_start_pct','share_end_pct','jpi_growth_pct','ai_proxy_growth_pct','non_ai_proxy_growth_pct','constant_ai_volume_share_pct','actual_minus_constant_volume_pp','classification']].to_string(index=False))
    print(robust.to_string(index=False))

if __name__=='__main__': main()
