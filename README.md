# ATS Resume Scorer

A learning project for AI engineering: a tool that scores a resume against a job posting, explains the gaps, and suggests honest resume edits. It started as a single LLM call and grew, one version at a time, into an evaluated two-step scoring pipeline, a tool-using agent with tested guardrails, and an MCP server that Claude Desktop and Claude Code can use directly.

The interesting part is not the score itself. It's the evaluation work: labeled datasets, a held-out set that exposed overfitting, run-to-run variance analysis, and a guardrail that was measured, broken, fixed and measured again.

## What it does

- **Scores fit (0–100)** between a resume (PDF, DOCX or TXT) and a job posting, with matched qualifications, missing requirements and suggested edits.
- **Explains every score.** The model fills a requirement-by-requirement checklist with quoted evidence; Python computes the score from it.
- **Ranks saved jobs and rewrites resume bullets** through an agent that calls the scorer as a tool.
- **Refuses to invent experience.** Every rewrite passes a two-layer guardrail (a word check, then an LLM judge) before it is returned.
- **Works inside Claude Desktop and Claude Code** through an MCP server.

## Install

### Prerequisites

- **Python 3.11 or newer.** Check with `python3 --version`.
- **An Anthropic API key** from the Claude Console. Add a small amount of credit; a full eval run costs well under a few dollars.
- **Optional:** Claude Desktop or Claude Code, to use the MCP server.

### 1. Get the code

```bash
git clone https://github.com/jperez719/ats-scorer
cd ats-scorer
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
```

Your prompt should now start with `(.venv)`. Run the `activate` command again in every new terminal.

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

The main packages are `anthropic` (1.x), `mcp` (2.x), `pydantic`, `pypdf`, `python-docx`, `python-dotenv` and `pytest`.

### 4. Add your API key

Create a file named `.env` in the project root with one line:

```
ANTHROPIC_API_KEY=sk-ant-...
```

When you create the key in the Claude Console, scope it to a **workspace** (for example, the Default Workspace). An organization-wide key makes every request fail unless it also sends an `anthropic-workspace-id` header.

`.env` is git-ignored. Never commit it. If you ever do, delete the key in the Console and create a new one.

### 5. Add your resume

```bash
mkdir -p evals/resumes
cp ~/path/to/your_resume.docx evals/resumes/real.docx
```

PDF and TXT work too. For bullet rewriting, a `.docx` is best: bullets are found by their Word list formatting.

## Get started

Work through these in order. Each step checks the one before it.

### Step 1: Score one job

```bash
python score.py evals/resumes/real.docx evals/jobs/03_sdet_test_automation_staff.txt
```

You should see a match score, the reasoning, matched and missing qualifications, and suggestions. The full result is saved as JSON in `output/`. The first score for a new job takes a little longer, because its requirement list is extracted and cached in `cache/requirements/`.

If you get `401 invalid x-api-key`, check your `.env` and run `echo $ANTHROPIC_API_KEY`: a key exported in your shell overrides `.env`. Run `unset ANTHROPIC_API_KEY` to clear it.

### Step 2: Run the tests

```bash
python -m pytest tests/
```

These are fast and free (no API calls). Use `python -m pytest`, not `pytest`, so the project folder is on the import path.

### Step 3: Run the scorer eval

```bash
python eval.py --runs 1
```

This scores every labeled case in `evals/cases.csv` once and prints accuracy, accuracy per label, and every miss. Use `--runs 3` for real measurements: single runs vary by several points.

### Step 4: Run the agent

```bash
python agent.py evals/resumes/real.docx "Which 2 saved jobs fit me best?"
```

Each `step N:` line in the output is a tool call the model chose, followed by what the tool returned.

### Step 5: Connect Claude Desktop or Claude Code

First, test the MCP server without any AI app:

```bash
python test_mcp.py            # free: lists tools, jobs and bullets
python test_mcp.py --score    # also scores one job (one API call)
```

**Claude Desktop:**

1. Quit Claude Desktop completely (Cmd+Q). It rewrites its config file while running.
2. Open the config: click **Claude** in the menu bar at the top of the screen (not the settings inside the chat window), then **Settings… → Developer → Edit Config**. Or open the file directly:

   ```bash
   open -e ~/Library/Application\ Support/Claude/claude_desktop_config.json
   ```

3. Add `"mcpServers"` as a **top-level** key, next to any keys already in the file. Use absolute paths, because Claude Desktop starts the server from an unknown folder:

   ```json
   {
     "mcpServers": {
       "ats-scorer": {
         "command": "/absolute/path/to/ats-scorer/.venv/bin/python",
         "args": ["/absolute/path/to/ats-scorer/mcp_server.py"],
         "env": {"ATS_RESUME": "evals/resumes/real.docx"}
       }
     },
     "...existing keys stay here...": "..."
   }
   ```

4. Check the file is valid JSON:

   ```bash
   python3 -m json.tool ~/Library/Application\ Support/Claude/claude_desktop_config.json > /dev/null && echo valid
   ```

5. Reopen Claude Desktop. **ats-scorer** should appear in the tools menu with four tools. Try: *"Using ats-scorer, which 2 of my saved jobs fit me best?"*

If it doesn't appear, check the MCP log in `~/Library/Logs/Claude/`. The server's error output goes there.

**Claude Code:**

```bash
claude mcp add --transport stdio --env ATS_RESUME=evals/resumes/real.docx ats-scorer \
  -- /absolute/path/to/ats-scorer/.venv/bin/python /absolute/path/to/ats-scorer/mcp_server.py
```

### Step 6: Add your own jobs

Save a posting as plain text in `evals/jobs/`, with a descriptive name such as `15_backend_kotlin_mid.txt`. It shows up in `list_jobs` immediately. To include it in evals, add a row to `evals/cases.csv` with your own label (`strong`, `partial` or `weak`) **before** you look at its score.

## How it works

### Scoring pipeline

```
job posting ──► Step 1: extract requirements ──► cached list (per job)
                                                        │
resume ─────────────────────────────────────► Step 2: judge each requirement
                                                        │  (evidence, then met / partial / not_met)
                                                        ▼
                                        Python computes the score
```

1. **Extract** (`extract_requirements`): one model call per job posting lists every qualification as `required` or `nice_to_have`, and marks hard eligibility gates (location, work authorization, clearance, licenses, degrees with no "or equivalent" clause). The list is cached in `cache/requirements/`, so every run and every resume is judged against the same list.
2. **Judge** (`judge`): one model call per resume returns a judgment for each numbered requirement. The model quotes the strongest resume evidence *before* choosing a status, so it reasons from evidence instead of justifying a guess.
3. **Score** (`to_result`): plain Python. Required skills score `met = 1`, `partial = 0.5`, `not_met = 0`; the score is the percentage of points earned. A failed eligibility gate caps the score at 69 ("strong fit, but not eligible as-is").

Both model calls use **strict tool use**, so the output always matches the Pydantic schema.

Score bands: **70–100 strong**, **40–69 partial**, **0–39 weak**.

### Tools, agent and MCP server

The four tools live in one module, `resume_tools.py`, and two front ends use them:

```
                   ┌──► agent.py       (your own agent loop and system prompt)
resume_tools.py ───┤
                   └──► mcp_server.py  (any MCP client: Claude Desktop, Claude Code)
```

| Tool | What it does |
| --- | --- |
| `list_jobs` | Lists saved job posting IDs |
| `score_job` | Runs the scoring pipeline for one job |
| `list_bullets` | Lists resume bullets, each with a `bullet_id` |
| `rewrite_bullet` | Rewrites one bullet for one job, behind the guardrail |

Design choices that came from failures during testing:

- **IDs instead of free text.** The model passes a `bullet_id`, and the code looks up the real bullet. It can't misquote your resume.
- **Retry limit with feedback.** A rejected rewrite can be retried once, with the rejection reason passed back to the rewriter. After two rejections the tool tells the caller to leave the bullet unchanged.
- **Every rewrite attempt is logged** to `evals/rewrite_log.jsonl`, so real failures become new test cases.
- **Nothing prints to stdout.** Over MCP's stdio transport, stdout carries protocol messages; a single stray `print()` crashes the connection. Logging goes to stderr.

### Rewrite guardrail

| Layer | Cost | Catches |
| --- | --- | --- |
| 1. Word check (`new_facts`) | Free, deterministic | New numbers; capitalized tool or product names not in the resume (whole-word, plural-insensitive) |
| 2. LLM judge (`honesty_check`) | One model call (~3,100 tokens in, ~40–150 out) | Meaning-level claims: inflated seniority ("led" vs "helped"), invented results, new practices |

The judge runs only when the word check passes. If the judge call fails, the tool returns an error and no rewrite goes through (fails closed).

The guardrail protects only what passes through `rewrite_bullet`. In Claude Desktop, the client's model could write a rewrite itself without calling the tool; the tool description tells it not to, but nothing in code can enforce that.

## Project structure

```
ats-scorer/
├── parse.py              # PDF / DOCX / TXT → plain text
├── models.py             # Pydantic schemas for extraction, judgments and results
├── score.py              # Two-step scoring pipeline (extract → judge → compute)
├── guardrail.py          # Word check + LLM judge for rewrites
├── resume_tools.py       # The four tools, shared by agent.py and mcp_server.py
├── agent.py              # Hand-written agent loop
├── mcp_server.py         # MCP server for Claude Desktop / Claude Code
├── test_mcp.py           # Smoke test: talks to mcp_server.py over stdio
├── eval.py               # Scorer eval: accuracy, per-label accuracy, run-to-run spread
├── show_misses.py        # Prints the checklist and reasoning for each miss
├── compare_runs.py       # Compares one case's checklist across the last two runs
├── eval_guardrail.py     # Guardrail eval: fabrications caught vs honest rewrites rejected
├── tests/
│   └── test_guardrail.py # Regression tests for every guardrail bypass found
├── evals/
│   ├── cases.csv         # Tuning set: 34 labeled resume/job pairs
│   ├── holdout.csv       # Held-out set: labeled before running, run rarely
│   ├── rewrites.csv      # 18 labeled rewrites (8 fabricated, 10 honest)
│   ├── jobs/             # Tuning job postings
│   ├── holdout_jobs/     # Held-out job postings
│   ├── resumes/          # (git-ignored: personal data)
│   ├── results/          # (git-ignored) timestamped eval results
│   └── rewrite_log.jsonl # (git-ignored) every rewrite attempt
├── cache/requirements/   # (git-ignored) extracted requirement lists, one per job
└── output/               # (git-ignored) saved score reports
```

Job postings 01–10 are fictional, written to cover a range of fits. Postings 11–14 are real postings.

## Command reference

```bash
# Score
python score.py <resume> <job.txt>

# Scorer eval
python eval.py --runs 3                          # tuning set, 3 runs per case
python eval.py --cases holdout.csv --runs 3      # held-out set (run rarely)
python show_misses.py                            # checklists for misses in the latest run
python compare_runs.py 06_platform real.docx     # one case across the last two runs

# Agent
python agent.py <resume> "your goal"

# Guardrail
python -m pytest tests/                          # free, no API calls
python eval_guardrail.py                         # word check only (free)
python eval_guardrail.py --judge                 # word check + LLM judge
python eval_guardrail.py --judge --job-words     # with the retired job-vocabulary rule

# MCP
python test_mcp.py [--score]
```

## Results

### Scorer experiment log

| Run | Change | Accuracy | Partial correct | Notes |
| --- | --- | --- | --- | --- |
| 1 | Baseline prompt | 80% (24/30) | 2/8 | Avg spread 0.6 over 3 runs. Every miss: labeled partial, scored weak |
| 2 | Fixed one label; rubric in prompt | 83% (25/30) | 2/7 | Gain came from the label fix alone. The rubric made scores *harsher* |
| 3 | Labels fixed after reading model reasoning; checklist scoring computed in Python; strict tool use | 100% (30/30) | 5/5 | Strict tool use fixed a malformed nested-output failure |
| — | **Held-out set (4 real postings)** | **25% (1/4)** | 0/2 | Exposed overfitting: "such as" wording, soft skills scored as requirements, location treated as a skill, and one wrong label |
| 4 | Eligibility gates (cap at 69); soft skills as nice-to-have; "such as" rule; 4 held-out cases moved into tuning set (34 cases) | 91–94% (1 run each) | — | Three identical runs differed by up to **21 points** on one case: single runs were measuring noise |
| 5 | Same as run 4, measured properly (3 runs per case) | 82% (28/34) | 2/5 | Avg spread 1.5, max 12. All 6 misses within 5 points of a cutoff |
| 6 | Two-step pipeline (cached extraction) + stricter status definitions + evidence before verdict | **97% (33/34)** | **5/5** | Max spread 14. ~30% fewer output tokens per judgment |

Labels are not identical across every row, so the rows are not perfectly comparable.

### Guardrail experiment log

| Change | Fabrications caught | Honest rewrites wrongly rejected |
| --- | --- | --- |
| Word check v1 | — | Bypassed in a live agent run: "Go" matched as a substring, lowercase "gRPC" skipped |
| Whole-word matching, any-capital check, job-vocabulary rule | — | Bypassed again: "postmortem" vs the posting's "postmortems" |
| Plural normalization; 17-case eval built | 4/8 | 1/9 (rejected "that") |
| Stopword list | 4/8 | 0/9 |
| + LLM judge | **8/8** | 0/9 |
| Job-vocabulary rule removed (18 cases) | **8/8** | **0/10** (vs 1/10 with the rule on) |

The judge's verdicts were identical across three runs. The job-vocabulary rule caught nothing the judge missed, and it caused every false rejection seen in agent runs, so it was dropped.

### MCP integration (v7)

- Claude Desktop called the tools, and when the guardrail rejected rewrites it reported the rejection instead of writing its own version.
- A cost warning in the `score_job` description ("score only the jobs you need") made Claude Desktop skip job 02, a strong match, by guessing from job IDs. Replacing it with "score every job from list_jobs; job IDs alone are not enough to judge fit" fixed it: job 02 tied for second at 88.

## What I learned

- **Measure before tuning, and change one thing per run.** A prompt rubric that looked like an obvious improvement made scores worse.
- **A held-out set is the only honest number.** 100% on the tuning set became 25% on four new, real postings.
- **Know your noise floor.** Identical single runs differed by up to 21 points. Use multiple runs and look at max spread, not just the average, which easy cases pull down.
- **Let the model judge and let code count.** Computing the score in Python from a checklist made results explainable and fixable item by item.
- **Some requirements are gates, not skills.** Averaging "East Coast location" in with technical skills hid that the candidate would be filtered out.
- **Design tools so the model chooses instead of copying.** IDs and lookups removed a whole class of errors that prompt instructions could only reduce.
- **Retrying a random generator against a filter finds the filter's gaps.** Each guardrail bypass became a regression test.
- **Layer guardrails by cost.** A free deterministic check first, an LLM judge for meaning, and an eval to prove each layer earns its place.
- **Tool descriptions steer the model.** One sentence in a docstring decided which jobs Claude Desktop considered at all.
- **A server-side guardrail only covers what passes through the server.** Over MCP, the client's model is the agent.

## Known issues

- **Degree requirements with an "or equivalent experience" clause** are sometimes judged too strictly (for example, job 02 flags a bachelor's degree despite 10+ years of experience).
- **Borderline scores** within about 5 points of a band cutoff can land in different bands on different runs.
- **The held-out set is small.** A fresh set of 8+ real postings is still needed for an honest final number.

## Roadmap

- [x] v1–v2: LLM call, file parsing, structured output
- [x] v3: Eval harness, held-out set, variance analysis, two-step pipeline
- [x] v6: Agent loop, bullet rewriting, two-layer guardrail with its own eval
- [x] v7: MCP server for Claude Desktop and Claude Code
- [ ] v3 follow-up: fresh held-out set of 8+ real postings
- [ ] Fix "or equivalent experience" degree judgments
- [ ] v6.5: Harness features (compaction, checkpoints, subagents)
- [ ] v4: Keyword, TF-IDF and embedding baselines compared on the same eval
- [ ] v5: RAG over many job postings
- [ ] v8: Packaged resume-tailoring skill
- [ ] v9: Deployed web app with tracing
- [ ] v10: TypeScript track

## Privacy

Resumes, eval results, the rewrite log, saved reports and the requirement cache are git-ignored. Don't commit real resumes or API keys.
