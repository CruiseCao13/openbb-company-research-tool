"""Export only public aggregate statistics for the independent base-R check."""

import csv
import json
from pathlib import Path
import sys


def main():
    evidence = Path(__file__).with_name("evidence")
    tests = json.loads((evidence / "summary.json").read_text())["tests"]
    writer = csv.writer(sys.stdout)
    writer.writerow(["hypothesis", "months", "effect", "lo", "hi", "raw_p", "adjusted"])
    for name, r in sorted(tests.items()):
        writer.writerow([name, r["months"], r["mean"], *r["ci95"], r["p"], r["holm"]])


if __name__ == "__main__":
    main()
