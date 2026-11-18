import csv
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

from parse import extract_text
from score import score
import argparse

EVAL_DIR = Path("evals")
parser = argparse.ArgumentParser()
parser.add_argument("--cases", default="cases.csv", help="CSV file inside evals/")
parser.add_argument("--runs", type=int, default=3, help="runs per case")
args = parser.parse_args()
RUNS_PER_CASE = args.runs


def band(value: float) -> str:
    """Convert a 0-100 score into the same labels you used."""
    if value >= 70:
        return "strong"
    if value >= 40:
        return "partial"
    return "weak"


def main() -> None:
    with open(EVAL_DIR / args.cases, newline="") as f:
        cases = list(csv.DictReader(f))

    results = []
    for i, case in enumerate(cases, 1):
        resume = extract_text(EVAL_DIR / case["resume"])
        job = extract_text(EVAL_DIR / case["job"])

        try:
            outputs = [score(resume, job) for _ in range(RUNS_PER_CASE)]
        except RuntimeError as e:
            print(f"[{i}/{len(cases)}] ERROR {case['resume']} vs {case['job']}: {e}")
            results.append({**case, "correct": False, "error": str(e)})
            continue
        scores = [o.score for o in outputs]
        median = statistics.median(scores)
        predicted = band(median)
        correct = predicted == case["expected"]

        results.append({
            **case,
            "scores": scores,
            "median": median,
            "spread": max(scores) - min(scores),
            "predicted": predicted,
            "correct": correct,
            "detail": outputs[0].model_dump(),  # reasoning, matched, missing
        })
        mark = "OK  " if correct else "MISS"
        print(f"[{i}/{len(cases)}] {mark} {case['resume']} vs {case['job']}: "
              f"expected {case['expected']}, got {predicted} {scores}")

    accuracy = sum(r["correct"] for r in results) / len(results)
    avg_spread = statistics.mean(r["spread"] for r in results if "spread" in r)

    print(f"\nAccuracy: {accuracy:.0%}  ({sum(r['correct'] for r in results)}/{len(results)})")
    print(f"Average spread across {RUNS_PER_CASE} runs: {avg_spread:.1f} points")
    print("\nBy label:")
    for label in ("strong", "partial", "weak"):
        hits = [r["correct"] for r in results if r["expected"] == label]
        if hits:
            print(f"  {label:8} {sum(hits)}/{len(hits)}")

    misses = [r for r in results if not r["correct"]]
    if misses:
        print("\nMisses to read:")
        for r in misses:
            if "error" in r:
                print(f"  {r['resume']} vs {r['job']}: ERROR")
            else:
                print(f"  {r['resume']} vs {r['job']}: expected {r['expected']}, "
                      f"got {r['predicted']} (median {r['median']})")

    name = Path(args.cases).stem
    out = EVAL_DIR / "results" / f"{datetime.now():%Y-%m-%d_%H%M}_{name}.json"
    out.write_text(json.dumps({
        "accuracy": accuracy,
        "avg_spread": avg_spread,
        "runs_per_case": RUNS_PER_CASE,
        "results": results,
    }, indent=2))
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()