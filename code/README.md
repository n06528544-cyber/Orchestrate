# Evidence-first marketing budget agent

The agent joins requests, briefs, scopes, ads, delivery, qualifying outcome and secondary reports, ad limits, A/B tests, and video segment metrics. It generates the required CSV, evidence traces, and an independent audit. It has two planner modes:

* **baseline** (default): a conservative allocation policy, not an AI model. This is the mode actually used to produce the included 500 rows because no model endpoint was configured in this environment.
* **model**: an OpenAI-compatible chat endpoint makes the proposed allocation, creative recommendations, and test designs from the retrieved evidence. Deterministic guards reject unsupported, ineligible, over-budget or over-cap allocations and nonexistent cited identifiers. Model mode aborts on error or invalid output rather than silently replacing it with a baseline result. The endpoint integration was exercised with a mocked response, not a real model run.

## Reproduce

Use Python 3.9+ with the standard library. Put the supplied unmodified `dataset/` beside `code/`, then from their parent directory:

```sh
python3 code/main.py
python3 code/evaluation/main.py
python3 code/evaluation/sample_check.py
python3 -m unittest discover -s code/tests -v
```

The first command writes `output.csv`, `code/traces.jsonl` and `code/evaluation/usage_report.md`; the evaluator writes `code/evaluation/evaluation.md` including the independent sample allocation comparison. The sample checker never changes scored output or its usage report. Flags `--data`, `--requests`, `--output`, `--traces` and `--usage-report` allow separate run paths. The supplied code ZIP excludes the dataset, not the required scored agent traces.

## Optional model mode

Configure a service you are authorized to use, outside the repository, then run:

```sh
export PLANNER_API_URL='https://YOUR-ENDPOINT/v1/chat/completions'
export PLANNER_MODEL='YOUR-MODEL'
# If needed, set PLANNER_API_KEY through your environment or secret manager.
# Optionally set PLANNER_INPUT_USD_PER_MILLION and PLANNER_OUTPUT_USD_PER_MILLION.
python3 code/main.py --planner model
python3 code/evaluation/main.py
```

No key is stored in source or traces. Model mode sends the case, brief, scoped evidence, and comparison data to the configured endpoint. By opting into `--vision`, local JPG/PNG images are also sent; when `ffmpeg` is installed, one frame from the midpoint of each available reported video window is included, up to 12 distinct windows per request. Check confidentiality and provider compatibility before enabling it. The service must support OpenAI-style `/chat/completions`, JSON-object responses and, for vision, image data URLs. No provider or endpoint is bundled or guaranteed. Video content cannot be interpreted without `ffmpeg` and a vision-capable model. The endpoint must report usage and pricing must be supplied to estimate cost; otherwise the report says unknown. The model can be nondeterministic even with temperature zero.

The model is prompted to cite available sources and exact copy. The code validates referenced IDs, dollar reconciliation, eligibility, confirmed outcome and passing secondary statuses, plus applicable ad/scope caps, before writing a row. It calculates the unallocated amount and compares a model's estimated test cost with remaining funds. It does **not** independently prove the estimate, dates, creative description, causal claim or rationale; human review is required. `--vision` may expose image content to the provider. Proposed tests do not reserve rollout funds.

## Methods and limitations

Evidence is cutoff-aware. Averages pool same-ad/scope deliveries only when each has usable qualifying and secondary results. Pending, unavailable and zero-outcome cohorts cannot justify spending. Baseline ranks by outcome efficiency or contribution per dollar, constrained by caps. It calculates a seeded Gamma–Poisson interval for historical outcome rate (Jeffreys prior); this is descriptive, assumes independent Poisson counts, and does not establish safety or future performance. It reads and hashes media and retrieves video engagement windows but does not interpret image or video content. Completed comparisons preserve recorded designs, assignments and arm-level counts; attribution of individual elements requires actual isolation. Unknown tests/costs are not fabricated.

The independent evaluator checks CSV coverage, JSON structure, evidence IDs and dates, budget, eligibility, caps, funded report values and secondary limits, and completed comparison assignments/counts. It marks every case **REVIEW** because it cannot fully verify creative semantics, peer relevance, test cost and timing, all question-specific restrictions, or optimality. Sample comparison is exact allocation only, not a measure of reasoning or scored quality. The included output is not model-generated, is not a verified winning submission and needs human review, especially vision-based creative work and complex requests. Historical rates need not predict marginal returns; the planner does not guarantee statistical comparability or future results. OpenAI-compatible model use and all output remain subject to the challenge rules and provider terms.
