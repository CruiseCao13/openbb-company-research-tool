"""Local acceptance. Compare the installed tool's actual measurement inputs with base R."""
import json
import math
from openbb_company_research_tool.monitor import worker, store, analytics
from validation.return_reference import r_reference


def main():
    db = store.connect(worker.paths()[1], True)
    cfg = worker.config()
    rate = store.rows(db,"macro_data","US3M")[0]["payload"]["value"]
    evidence = {}
    for ticker in cfg["companies"]:
        snap = store.rows(db,"research_snapshots",ticker)[0]["payload"]
        _, request = analytics.quote_window(db,ticker,cfg,rate)
        if request is None or not snap.get("risk",{}).get("checks"):
            evidence[ticker] = {"status":"INSUFFICIENT_DATA"}
            continue
        r = r_reference(request)
        assert len(r)==8
        errors = {}
        for key,value in r.items():
            actual = snap["risk"]["checks"][key]
            assert math.isclose(actual["value"],value,abs_tol=actual["atol"],rel_tol=actual["rtol"]), (ticker,key)
            errors[key] = actual["value"]-value
        evidence[ticker] = {"status":"MATCH","differences":errors,
                            "input_digest":snap["risk"]["input_digest"]}
    db.close()
    print(json.dumps(evidence,indent=2,allow_nan=False))


if __name__ == "__main__":
    main()
