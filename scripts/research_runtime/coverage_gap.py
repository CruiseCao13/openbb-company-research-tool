"""Audit the first pricing obstacles using only original accession and period data."""
from collections import Counter
import json

import pandas as pd
from panel import connect


def tax_reasons(x):
    flags = pd.Series("other_path",index=x.index)
    failed = x.fcff.eq("missing_tax_or_nonpositive_pretax")
    flags.loc[failed & x.pretax.isna()] = "pretax_not_reported"
    flags.loc[failed & x.pretax.le(0)] = "nonpositive_pretax"
    flags.loc[failed & x.pretax.gt(0) & x.tax.isna()] = "missing_tax"
    if flags.eq("other_path").sum()!=(~failed).sum():
        raise ValueError("pricing rejection cannot be reconciled")
    return flags


def audit(root,raw,out):
    rows = []
    reasons = Counter()
    for prefix in ("lock","extra_lock","pool_lock"):
        for year in range(2015,2020):
            folder = root/(prefix+str(year))
            exclusions = json.loads((folder/"exclusions.json").read_text())
            source = json.loads((folder/"result.json").read_text())
            if Counter(x["reason"] for x in exclusions)!=source["exclusions"]:
                raise ValueError("attrition mismatch")
            for x in exclusions:
                reasons[x["reason"]]+=1
                if x["reason"]=="unpriced_or_forecast_unavailable":
                    forecast,fcff,fcfe = x["details"]
                    rows.append(dict(cik=x["issue"].split(":")[1],accession=x["accession"],
                          day=x["day"],forecast=forecast,fcff=fcff,fcfe=fcfe))
    rejects = pd.DataFrame(rows)
    if rejects.duplicated(["cik","day"]).any():
        raise ValueError("duplicate excluded origin")
    with connect() as db:
        db.read_parquet(str(root/"fundamentals/drivers.parquet")).create_view("d")
        db.read_parquet(str(raw/"edgar_xbrl_companyfacts/Facts_UsGaap.parquet")).create_view("facts")
        db.register("rejected",rejects)
        db.execute("""
            create temp table same_period as
            select d.cik,d.accession,f.item,
                   case when count(*)=count(try_cast(val_text as decimal(32,4)))
                      and count(distinct val_text)=1 then max(try_cast(val_text as decimal(32,4))) end as amount
              from facts f join d on f.accn=d.accession and f.filed::date=d.filed
                and regexp_extract(f.source_folder,'^CIK([0-9]{10})_',1)=d.cik
                and f.start::date=d.fiscal_start and f.end::date=d.fiscal_end
              where f.form='10-K' and f.fp='FY' and f.unit_type='USD'
                and item in ('IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments',
                  'IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest')
              group by d.cik,d.accession,f.item
        """)
        db.execute("""
            create temp table checks as
            with sums as (
              select cik,accession,max(amount) filter(where contains(item,'BeforeIncomeTaxes')) as alternative,
                  max(amount) filter(where contains(item,'IncludingPortion')) as after_tax
              from same_period group by cik,accession
            )
            select d.cik,d.accession,d.pretax,d.tax,d.net_borrowing,d.available_from,d.censor_from,
                   sums.alternative,sums.after_tax+d.tax as implied,
                   sums.after_tax+d.tax=d.pretax as bridge_agrees,
                   sums.after_tax+d.tax=sums.alternative as alternate_agrees
              from d left join sums using(cik,accession)
        """)
        x = db.sql("""select * from rejected join checks using(cik,accession)
            where day::date>=available_from and (censor_from is null or day::date<censor_from)
            order by cik,day""").df()
        validation = db.sql("""select count(bridge_agrees) as paired,
            count(*) filter(where bridge_agrees) as equal_amounts,
            count(*) filter(where not bridge_agrees) as unequal_amounts from checks""").df().iloc[0]
    if len(x)!=len(rejects):
        raise ValueError("invalid point-in-time input")
    x["tax_reason"] = tax_reasons(x)
    missing = x[x.tax_reason=="pretax_not_reported"]
    x.to_parquet(out/"excluded.parquet",index=False)
    return dict(exclusions=dict(reasons),pricing_exclusions=len(x),distinct_issuers=x.cik.nunique(),
                forecasts=x.forecast.value_counts().to_dict(),fcff=x.fcff.value_counts().to_dict(),
                fcfe=x.fcfe.value_counts().to_dict(),tax_reasons=x.tax_reason.value_counts().to_dict(),
                borrowing_unreported=int(x.net_borrowing.isna().sum()),
                alternative_present=int(missing.alternative.notna().sum()),
                alternative_cross_checks=int(missing.alternate_agrees.notna().sum()),
                alternative_equal=int(missing.alternate_agrees.sum()),
                observed_bridge=validation.astype(int).to_dict(),replacements=0,action="NO_ACTION")
