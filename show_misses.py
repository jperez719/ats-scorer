import json
from pathlib import Path

latest = max(Path("evals/results").glob("*.json"))
data = json.loads(latest.read_text())
print(f"File: {latest.name}  accuracy {data['accuracy']:.0%}\n")

for r in data["results"]:
    if r["correct"]:
        continue
    print("=" * 70)
    print(f"{r['resume']} vs {r['job']}")
    print(f"expected {r['expected']}, got {r['predicted']} (median {r['median']})\n")
    detail = r.get("detail")
    if not detail:
        print("No detail saved. Check the eval.py change from my last message.\n")
        continue
    print("Reasoning:", detail["reasoning"], "\n")
    reqs = detail.get("requirements", [])
    if reqs:
        required = [q for q in reqs if q["kind"] == "required"]
        print(f"Checklist ({len(required)} required, {len(reqs) - len(required)} nice-to-have):")
        for q in reqs:
            mark = {"met": "+", "partial": "~", "not_met": "-"}[q["status"]]
            tag = "REQ " if q["kind"] == "required" else "nice"
            print(f"  {mark} [{tag}] {q['requirement']}")
            if q["status"] != "not_met":
                print(f"        evidence: {q['evidence']}")
        print()
    print("Matched:")
    for m in detail["matched"]:
        print("  +", m)
    print("Missing:")
    for m in detail["missing"]:
        print("  -", m)
    print()