"""Reproduce the 12 answers, cleaning audit, unit cost ledger, experiment and bonus outputs."""
from pathlib import Path
import os, re, json, math, argparse, zipfile, urllib.request
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
ROOT=Path(__file__).resolve().parent
SOURCE='https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip'

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--download',action='store_true',help='Download original dataset into data/raw')
    ap.add_argument('--cleaned-dir',type=Path,help='Optional path to supplied cleaned CSVs for reconciliation')
    args=ap.parse_args()
    cleaned_dir=args.cleaned_dir.resolve() if args.cleaned_dir else None
    os.chdir(ROOT)
    raw=Path('data/raw')
    if args.download:
        raw.mkdir(parents=True,exist_ok=True)
        archive=Path('data/zippto_raw.zip')
        urllib.request.urlretrieve(SOURCE,archive)
        with zipfile.ZipFile(archive) as z:
            for name in ['orders.csv','customers.csv','stores.csv','riders.csv','experiment_assignment.csv','cost_sheet.json','cost_rider_by_hour.csv','README.md','questions.md']:
                (raw/name).write_bytes(z.read(name))
    if not (raw/'orders.csv').exists():
        raise SystemExit('Extract the dataset into data/raw or run with --download.')
    out=Path('results');out.mkdir(exist_ok=True)
    con=duckdb.connect()
    con.execute(Path('sql/01_prepare.sql').read_text())
    def query(s): return con.execute(s).df()
    def write(name,df):
        df.to_csv(out/(name+'.csv'),index=False);return df
    def named_sql(file, pattern, prefix=''):
        parts=re.split(pattern,Path(file).read_text())
        return {parts[i]:write(prefix+parts[i].lower(),query(parts[i+1])) for i in range(1,len(parts),2)}
    ans=named_sql('sql/02_answers.sql',r'(?m)^-- Q(\d+)\s*\n','q')
    audit=named_sql('sql/03_audit.sql',r'(?m)^-- ([A-Z_]+)\s*\n')
    for v in ['economics_by_band','economics_by_city_band','store_night_ledger']:
        write(v,query('SELECT * FROM '+v))
    # Assert substantive duplicates reconcile, foreign keys and linked refunds have no failures.
    a=audit['AUDIT_COUNTS'].set_index('issue').value
    for check in ['Duplicate IDs with substantive conflict after normalizing','Raw UTC/source-system disagreement','Raw unknown city aliases','Unlinked clean refunds','Clean duplicate order IDs','Clean unknown/city mismatch','Missing delivered assignment or cost','Missing delivered minutes','Refund exceeds order GMV','Night orders outside enabled stores']:
        assert a[check]==0,(check,a[check])
    assert a['Raw rows']==a['Extra rows by order_id']+a['Test rows after deduplication']+a['Clean delivered']+a['Clean cancelled']+a['Clean refund rows']
    assert query('SELECT count(*)=count(DISTINCT customer_id) AS ok FROM assignments').iloc[0,0]
    assert query('SELECT count(*)=count(DISTINCT customer_id) AS ok FROM customers').iloc[0,0]
    assert query('SELECT (SELECT count(*) FROM assignments)=(SELECT count(*) FROM experiment_users) AS ok').iloc[0,0]
    assert query('SELECT sum(orders)=(SELECT count(*) FROM night) AS ok FROM store_night_ledger').iloc[0,0]
    # Reconcile with supplied clean files, if present; no dependency on them for the primary analysis.
    if cleaned_dir:
        def load(name):
            options=[cleaned_dir/name,cleaned_dir/name.replace('.','(1).',1)]
            return pd.read_csv(next(p for p in options if p.exists()))
        supplied=load('orders_cleaned_delivered.csv')
        canon=query('SELECT order_id,city,created_at_ist,gmv,discount,delivery_fee,refunded_amount,net_gmv,week_num,hour_ist,is_night,since_launch,on_time,experiment_group,net_revenue,variable_cm FROM delivered')
        merged=supplied.merge(canon,on='order_id',how='outer',indicator=True,suffixes=('_file','_raw'),validate='one_to_one')
        assert merged._merge.eq('both').all()
        exact_fields=['city','gmv','discount','delivery_fee','refunded_amount','net_gmv','week_num','hour_ist','is_night','since_launch','on_time','experiment_group']
        for k in exact_fields:
            if pd.api.types.is_numeric_dtype(merged[k+'_raw']):
                assert np.allclose(merged[k+'_file'],merged[k+'_raw'],rtol=0,atol=1e-7)
            else: assert merged[k+'_file'].eq(merged[k+'_raw']).all(),k
        assert pd.to_datetime(merged.created_at_ist_file).eq(merged.created_at_ist_raw).all()
        assert np.max(abs(merged.net_revenue_file-merged.net_revenue_raw))<=0.005001
        for status in ['cancelled','refunds']:
            f=load('orders_cleaned_'+status+'.csv')
            raw_ids=query('SELECT order_id FROM '+ ('refunds' if status=='refunds' else "clean WHERE status='CANCELLED'"))
            assert set(f.order_id)==set(raw_ids.order_id) and len(f)==len(raw_ids)
        launch=merged[merged.since_launch_raw]
        note={'delivered_ids_matched':len(merged),'cancelled_ids_matched':a['Clean cancelled'].item(),'refund_ids_matched':a['Clean refund rows'].item(),
              'launch_revenue_difference_exact_minus_supplied_INR':float((launch.net_revenue_raw-launch.net_revenue_file).sum()),
              'night_revenue_difference_exact_minus_supplied_INR':float((launch.loc[launch.is_night_raw,'net_revenue_raw']-launch.loc[launch.is_night_raw,'net_revenue_file']).sum())}
        (out/'cleaned_reconciliation.json').write_text(json.dumps(note,indent=2))
    # One row per randomized customer, including all zero-order users.
    u=query('SELECT * FROM experiment_users')
    pre=query("""SELECT customer_id,count(*) AS pre_orders,sum(gmv) AS pre_gmv
               FROM delivered WHERE NOT since_launch GROUP BY 1""")
    u=u.merge(pre,how='left',on='customer_id');u[['pre_orders','pre_gmv']]=u[['pre_orders','pre_gmv']].fillna(0)
    u['signup_age_days']=(pd.Timestamp('2026-09-28')-pd.to_datetime(u.signup_date)).dt.days
    t=u[u.experiment_group=='free_delivery']; c=u[u.experiment_group=='control']
    n_t,n_c=len(t),len(c)
    srm=stats.chisquare([n_t,n_c],[len(u)/2]*2)
    city=stats.chi2_contingency(pd.crosstab(u.city,u.experiment_group),correction=False)
    write('randomization_checks',pd.DataFrame([
        {'test':'Sample ratio mismatch (50:50)','statistic':srm.statistic,'p_value':srm.pvalue,'df':1},
        {'test':'City × assignment chi-square','statistic':city.statistic,'p_value':city.pvalue,'df':city.dof}]))
    write('assignment_by_city',pd.crosstab(u.city,u.experiment_group).reset_index())
    def effect(label, a,b,ratio_col=None):
        # Ratio of totals and customer-clustered linearization. Otherwise use user-level means.
        if ratio_col:
            x=a[ratio_col].to_numpy(float); y=b[ratio_col].to_numpy(float)
            ar=a.night_orders.to_numpy(float);br=b.night_orders.to_numpy(float)
            mt=x.sum()/ar.sum();mc=y.sum()/br.sum()
            xa=(x-mt*ar)/ar.mean();xb=(y-mc*br)/br.mean()
        else:
            xa=np.asarray(a,float);xb=np.asarray(b,float);mt=xa.mean();mc=xb.mean()
        va=xa.var(ddof=1)/len(xa);vb=xb.var(ddof=1)/len(xb)
        se=math.sqrt(va+vb); diff=mt-mc
        df=(va+vb)**2/(va**2/(len(xa)-1)+vb**2/(len(xb)-1)) if se else np.inf
        crit=stats.t.ppf(.975,df)
        return dict(metric=label,free=mt,control=mc,difference=diff,ci_low=diff-crit*se,ci_high=diff+crit*se,
                    p_value=2*stats.t.sf(abs(diff/se),df) if se else float(diff==0),
                    lift_pct=100*diff/mc if mc else np.nan)
    baseline=pd.DataFrame([effect(k,t[col],c[col]) for k,col in [('Prelaunch orders / user','pre_orders'),('Prelaunch GMV / user (INR)','pre_gmv'),('Signup age (days)','signup_age_days')]])
    write('baseline_balance',baseline)
    effects=pd.DataFrame([effect('Night conversion (fraction)',t.converted,c.converted),effect('Night orders / assigned user',t.night_orders,c.night_orders),
      effect('Night variable CM / assigned user (INR)',t.night_variable_cm,c.night_variable_cm),
      effect('Night AOV (INR/order)',t,c,'night_gmv'),effect('Night variable CM / order (INR)',t,c,'night_variable_cm')])
    # Holm adjusted p-values over five post-launch outcomes; primary orders/user pre-specified by brief.
    p=effects.p_value.to_numpy(); idx=np.argsort(p); adjusted=np.empty(len(p)); adjusted[idx]=np.minimum(1,np.maximum.accumulate(p[idx]*(len(p)-np.arange(len(p)))))
    effects['holm_p']=adjusted
    write('experiment_effects',effects)
    # Relative frequency lift CI (log-ratio delta method, user-level variances).
    mt=t.night_orders.mean(); mc=c.night_orders.mean()
    log_se=math.sqrt(t.night_orders.var(ddof=1)/(len(t)*mt**2)+c.night_orders.var(ddof=1)/(len(c)*mc**2))
    log_rr=math.log(mt/mc)
    write('frequency_lift_ci',pd.DataFrame([{'relative_lift_pct':100*(mt/mc-1),'ci_low_pct':100*math.expm1(log_rr-1.96*log_se),'ci_high_pct':100*math.expm1(log_rr+1.96*log_se)}]))
    # Sensitivity: adjust for observed small signup-age imbalance, baseline demand and city.
    cov=u[['pre_orders','pre_gmv','signup_age_days']].astype(float)
    cov=(cov-cov.mean())/cov.std()
    city_dummies=pd.get_dummies(u.city,drop_first=True,dtype=float)
    X=np.column_stack([np.ones(len(u)),(u.experiment_group=='free_delivery').astype(float),cov,city_dummies])
    adjusted_rows=[]
    for label,col in [('Night orders / assigned user','night_orders'),('Night variable CM / assigned user (INR)','night_variable_cm')]:
        yy=u[col].to_numpy(float); beta=np.linalg.lstsq(X,yy,rcond=None)[0]; residual=yy-X@beta
        bread=np.linalg.inv(X.T@X); meat=(X*residual[:,None]).T@(X*residual[:,None])
        vcov=bread@meat@bread*len(u)/(len(u)-X.shape[1]); se=math.sqrt(vcov[1,1]); d=beta[1]
        adjusted_rows.append({'metric':label,'adjusted_treatment_effect':d,'ci_low':d-1.96*se,'ci_high':d+1.96*se,'p_value':2*stats.norm.sf(abs(d/se))})
    write('adjusted_sensitivity',pd.DataFrame(adjusted_rows))
    write('fee_compliance',query('SELECT experiment_group,count(*) AS orders,count(*) FILTER(WHERE delivery_fee=0) AS zero_fee_orders,avg(delivery_fee) AS avg_fee FROM night GROUP BY 1 ORDER BY 1'))
    arm=query("""WITH n AS (SELECT store_id,order_date,experiment_group,count(*) AS arm_orders FROM night GROUP BY 1,2,3),
         shares AS (SELECT city,experiment_group,count(*) AS users,count(*)/sum(count(*)) OVER(PARTITION BY city) AS city_share FROM experiment_users GROUP BY 1,2),
         ledger AS (SELECT sh.experiment_group,sum(l.fixed_cost*CASE WHEN l.orders>0 THEN coalesce(n.arm_orders,0)/l.orders ELSE sh.city_share END) AS allocated_fixed
          FROM store_night_ledger l JOIN shares sh ON sh.city=l.city LEFT JOIN n ON n.store_id=l.store_id AND n.order_date=l.night_date AND n.experiment_group=sh.experiment_group GROUP BY 1)
         SELECT u.experiment_group,count(*) AS assigned,sum(converted::INTEGER) AS converted,
         sum(night_orders) AS orders,sum(night_gmv) AS gmv,sum(night_variable_cm) AS variable_cm,
         l.allocated_fixed,sum(night_variable_cm)-l.allocated_fixed AS full_cm,
         (sum(night_variable_cm)-l.allocated_fixed)/sum(night_orders) AS full_cm_per_order
         FROM experiment_users u JOIN ledger l USING(experiment_group) GROUP BY u.experiment_group,l.allocated_fixed ORDER BY 1""")
    write('experiment_arm_economics',arm)
    weekly=query('SELECT customer_id,week_num,count(*) AS n FROM night GROUP BY 1,2')
    w=weekly.pivot(index='customer_id',columns='week_num',values='n').reindex(index=u.customer_id,columns=range(9,17)).fillna(0)
    tmask=u.experiment_group.to_numpy()=='free_delivery'
    weeks=[]
    for k in range(9,17):
        arr=w[k].to_numpy(); weeks.append({'week':k,**effect('Weekly night orders/user',arr[tmask],arr[~tmask])})
    write('weekly_experiment',pd.DataFrame(weeks))
    change=(w.loc[:,13:16].mean(axis=1)-w.loc[:,9:12].mean(axis=1)).to_numpy()
    novelty=pd.DataFrame([effect('Late vs early change in weekly orders/user: treatment minus control',change[tmask],change[~tmask])])
    write('novelty_contrast',novelty)
    # Observational bonus: compare day purchasing by whether the user ever ordered at night since launch.
    day=query("""SELECT customer_id,count(*) FILTER(WHERE since_launch AND NOT is_night) AS post_day_orders,
                  count(*) FILTER(WHERE NOT since_launch AND NOT is_night) AS pre_day_orders
                FROM delivered GROUP BY customer_id""")
    b=u[['customer_id','converted']].merge(day,on='customer_id',how='left').fillna(0)
    b['day_change']=b.post_day_orders-b.pre_day_orders
    bonus=b.groupby('converted').agg(users=('customer_id','size'),pre_day_per_user=('pre_day_orders','mean'),post_day_per_user=('post_day_orders','mean'),change=('day_change','mean')).reset_index()
    write('bonus_day_habit',bonus)
    spill=u[['customer_id','experiment_group']].merge(day,on='customer_id',how='left').fillna(0)
    write('bonus_day_spillover_itt',pd.DataFrame([effect('Postlaunch day orders per assigned user',spill.loc[spill.experiment_group=='free_delivery','post_day_orders'],spill.loc[spill.experiment_group=='control','post_day_orders'])]))
    # Simple 4-week baseline forecast: rolling trailing-4 mean; test weeks 13-16 out of sample.
    actual=query('SELECT week_num,count(*) AS orders FROM night GROUP BY 1 ORDER BY 1')
    vals=actual.orders.to_numpy(float)
    holdout=np.array([vals[i-4:i].mean() for i in range(4,len(vals))])
    mae=float(np.abs(vals[4:]-holdout).mean())
    forecast=pd.DataFrame({'week':range(17,21),'forecast_orders':np.repeat(vals[-4:].mean(),4),'holdout_mae':mae})
    write('bonus_forecast',forecast);write('weekly_night_demand',actual)
    print('Reproduced all 12 answers and checks. Results:',out.resolve())
if __name__=='__main__': main()
