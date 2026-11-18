import json
import sys
from pathlib import Path

job_key = sys.argv[1]                                       # e.g. 06_platform
resume = sys.argv[2] if len(sys.argv) > 2 else "real.docx"

for f in sorted(Path("evals/results").glob("*_cases.json"))[-2:]:
    data = json.loads(f.read_text())
    for r in data["results"]:
        if job_key in r["job"] and r["resume"].endswith(resume) and "detail" in r:
            reqs = r["detail"]["requirements"]
            req = [q for q in reqs if q["kind"] == "required"]
            print(f"\n{f.name}: score {r['median']}, "
                  f"{len(req)} required, {len(reqs) - len(req)} nice-to-have")
            for q in req:
                gate = "GATE " if q.get("dealbreaker") else ""
                print(f"  {q['status']:8} {gate}{q['requirement'][:75]}")