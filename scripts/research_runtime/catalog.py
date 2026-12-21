"""Private DuckDB snapshot with physical tables, no mutable external views."""
import json
import duckdb


def build(root, raw, out):
    tables = {p.stem:p for folder in ("archive","fundamentals","market","forecast","cash",
                                       "candidates","score","study","audit")
              for p in sorted((root / folder).glob("*.parquet"))}
    tables["treasury"] = raw / "yahoo-finance-data/daily_treasury_yield.parquet"
    tables["split_events"] = raw / "yahoo-finance-data/stock_split_events.parquet"
    tables["dividend_events"] = raw / "yahoo-finance-data/stock_dividend_events.parquet"
    path = out / "research.duckdb"
    counts = {}
    with duckdb.connect(str(path), config={"memory_limit":"1150MB","threads":2,
                        "max_temp_directory_size":"3GB","preserve_insertion_order":False}) as db:
        for name, src in tables.items():
            if not name.isidentifier():
                raise ValueError("invalid table")
            db.read_parquet(str(src)).create(name)
            counts[name] = db.table(name).count("*").fetchone()[0]
        db.execute("checkpoint")
    with duckdb.connect(str(path), read_only=True) as db:
        score = json.loads((root / "score/result.json").read_text())
        if (db.table("actions").count("*").fetchone()[0] != score["actions"]
                or counts["paths"] != score["observed"] * 21
                or counts["drivers"] != json.loads((root/"fundamentals/result.json").read_text())["rows"]
                or db.sql("""select cik,day from actions group by cik,day
                    having count(*)<>6 or count(distinct action)<>6""").fetchone() is not None):
            raise ValueError("private catalog cardinality")
    return dict(tables=counts, bytes=path.stat().st_size, action="NO_ACTION")
