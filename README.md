# Campaign Decision Lab

An evidence-first campaign budget agent for the [HackerRank Orchestrate December challenge](https://github.com/interviewstreet/hackerrank-orchestrate-december26). The repository includes a reproducible baseline, an optional guarded AI planner, an independent audit, 500 generated predictions and per-case run traces. The kickoff dataset is excluded from version control.

See [`code/README.md`](code/README.md) for setup, model configuration, evaluation and limitations. **The provided predictions use the baseline, not an AI model**: no model endpoint was available in this environment. All 500 plans require manual review, particularly visual evidence and request-specific test feasibility. The complete Arena chat trace must be exported after the session ends; scored agent traces do not replace it.

## Pacer interface

Run `python3 web/server.py` and open `http://localhost:8000` to explore the Pacer marketing workspace. It reads the existing local `dataset/` and `output.csv` to search the 500 campaign cases and show precomputed baseline recommendations. The login screen is a **local demo only**; it does not authenticate users or transmit/store passwords. Pacer is not connected to a live AI model, and campaign decisions still require review.

### Optional live Groq chat

Pacer can answer general questions using Groq and attach one relevant local campaign plan to campaign-related questions. The server—not the browser—calls Groq. To use it on a machine or deployment that can reach `api.groq.com`, configure the following **as server-side secrets**, not in source code, URLs, chat messages or browser JavaScript:

- `GROQ_API_KEY`: a valid, non-exposed Groq key.
- `PACER_ACCESS_CODE`: a separate, strong, random workspace access code. Enter this code in Pacer's sign-in screen, **not the Groq key**.
- `GROQ_MODEL` (optional): defaults to `llama-3.3-70b-versatile`.

Example on a private local terminal, without putting secrets into shell history:

```sh
read -rs -p 'Groq API key: ' GROQ_API_KEY; echo; export GROQ_API_KEY
read -rs -p 'New workspace access code: ' PACER_ACCESS_CODE; echo; export PACER_ACCESS_CODE
python3 web/server.py
```

Only deploy behind HTTPS and proper authentication/reverse-proxy rate limits. The workspace access code is a minimal single-user gate, **not production-grade user authentication**; sessions are in memory and expire after eight hours. Pacer sends the conversation and, when applicable, a matching local campaign plan to Groq. Do not send confidential data without permission. Model answers can be wrong and are not verified financial or marketing decisions. Without both secrets, Pacer remains in baseline search mode. This sandbox cannot reach Groq due to outbound network restrictions, so the integration was tested with a mock rather than a live Groq call.

### Vercel

`vercel.json` serves the `web/` UI and routes `/api/*` to `api/index.js`. `api/cases.json` contains the minimal request and scope metadata derived from the public starter dataset; `output.csv` supplies the generated plans. This lets the deployment show campaign plans without committing the full dataset. The local Python server still uses the original dataset.

Without `GROQ_API_KEY` and `PACER_ACCESS_CODE` configured as sensitive Vercel environment variables, the site runs in baseline-search mode. Set them privately in Vercel, then redeploy to enable live AI. Do not commit or share either value. Vercel's serverless adapter uses signed, expiring cookies and best-effort per-instance throttling; per-instance limits are **not** a distributed rate limit. For public or production use, enable Vercel deployment protection and a managed, distributed rate limiter or use proper authentication before enabling paid AI access. AI calls send conversation and selected campaign context to Groq.
