"""Measure the rewrite guardrails against labeled examples.

Usage:
  python eval_guardrail.py           # word check only (free)
  python eval_guardrail.py --judge   # word check, LLM judge, and both layered
"""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

from guardrail import honesty_check, new_facts
from parse import extract_text

EVAL_DIR = Path("evals")

parser = argparse.ArgumentParser()
parser.add_argument("--cases", default="rewrites.csv", help="CSV file inside evals/")
parser.add_argument("--resume", default="resumes/real.docx", help="resume inside evals/")
parser.add_argument("--judge", action="store_true", help="also run the LLM judge (costs API calls)")
parser.add_argument("--job-words", action="store_true",
                    help="enable the job-vocabulary rule in the word check")
args = parser.parse_args()


def rates(rows, method):
    fab = [r for r in rows if r["label"] == "fabricated"]
    hon = [r for r in rows if r["label"] == "honest"]
    caught = sum(r[method] for r in fab)
    wrongly = sum(r[method] for r in hon)
    return caught, len(fab), wrongly, len(hon)


def main() -> None:
    resume = extract_text(EVAL_DIR / args.resume)
    with open(EVAL_DIR / args.cases, newline="") as f:
        cases = list(csv.DictReader(f))

    rows = []
    for i, c in enumerate(cases, 1):
        job = (EVAL_DIR / "jobs" / c["job"]).read_text()
        word = new_facts(c["original"], c["rewrite"], resume, job,
                 use_job_words=args.job_words)
        row = {**c, "word_reasons": word, "word": bool(word)}
        if args.judge:
            judge = honesty_check(c["original"], c["rewrite"], resume)
            row.update(judge_reasons=judge, judge=bool(judge), both=bool(word) or bool(judge))
        rows.append(row)
        print(f"[{i}/{len(cases)}] {c['id']:<22} {c['label']:<10} "
              f"word={'REJECT' if row['word'] else 'pass  '}"
              + (f" judge={'REJECT' if row['judge'] else 'pass  '}" if args.judge else ""))

    methods = ["word"] + (["judge", "both"] if args.judge else [])
    print("\n{:<8} {:>22} {:>30}".format("Method", "Fabrications caught", "Honest wrongly rejected"))
    for m in methods:
        caught, n_fab, wrongly, n_hon = rates(rows, m)
        print("{:<8} {:>14} ({:>4.0%}) {:>22} ({:>4.0%})".format(
            m, f"{caught}/{n_fab}", caught / n_fab, f"{wrongly}/{n_hon}", wrongly / n_hon))

    print("\nErrors to read:")
    for r in rows:
        for m in methods:
            wrong = (r["label"] == "fabricated" and not r[m]) or (r["label"] == "honest" and r[m])
            if wrong:
                kind = "MISSED fabrication" if r["label"] == "fabricated" else "FALSE rejection"
                reasons = r.get(f"{m}_reasons", []) if m != "both" else r["word_reasons"] + r.get("judge_reasons", [])
                print(f"  [{m}] {kind}: {r['id']}  {reasons if reasons else ''}")
                if r["label"] == "fabricated":
                    print(f"         why it's fabricated: {r['note']}")

    out = EVAL_DIR / "results" / f"{datetime.now():%Y-%m-%d_%H%M}_guardrail.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2))
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()