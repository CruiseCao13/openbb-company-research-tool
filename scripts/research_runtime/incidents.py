"""Separate filing coverage from article-level event identification."""
from panel import connect


def coverage(root, out):
    with connect() as db:
        for key, path in (("idx","filing_index/index"),("m","master/master"),
                          ("miss","audit/misses"),("reviewed","filing_review/review")):
            db.read_parquet(str(root/(path+".parquet"))).create_view(key)
        # Do not turn an absent item list into a negative event label.
        db.execute("""
            create temp table event_link as
              select distinct x.cik,x.origin,x.day,m.accession,m.filed,
                  i.accession is not null as detail_present,
                  i.results_item as item_202
              from miss x join m on m.cik=x.cik and m.form='8-K'
                    and abs(date_diff('day',x.day,m.filed))<=1
              left join idx i on i.cik=m.cik and i.accession=m.accession
                    and i.form=m.form and i.filed=m.filed
        """)
        db.execute("""
            create temp table watch as
              select distinct x.cik,x.origin,x.end_day,m.accession,m.filed,m.form,
                     m.filed<x.origin as prior_notice
              from reviewed x join m on m.cik=x.cik and m.form in ('25','25-NSE')
              where m.filed between x.origin-interval 1 year and x.end_day
        """)
        for name in ("event_link","watch"):
            db.sql(f"select * from {name} order by cik,origin,accession").write_parquet(
                str(out/(name+".parquet")))
        events = db.sql("""select count(distinct (cik,origin)) as affected_windows,
            count(distinct accession) as nearby_accessions,
            count(distinct accession) filter(where not detail_present) as missing_detail,
            count(distinct (cik,origin)) filter(where item_202) as results_item_windows
            from event_link""").df()
        notices = db.sql("""select count(distinct (cik,origin)) as flagged_windows,
            count(distinct cik) as issuers, count(distinct accession) as distinct_notices,
            count(distinct accession) filter(where not prior_notice) as within_window,
            count(distinct accession) filter(where prior_notice) as prior_to_window
            from watch""").df()
    return dict(events=events.to_dict("records")[0], notices=notices.to_dict("records")[0],
                identified_settlements=0, action="NO_ACTION")
