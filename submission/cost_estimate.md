# Cost estimate

| | |
| --- | --- |
| Model | `gpt-5-mini` (comparison model: `gpt-4.1-mini`), chosen in `LLM_MODEL` |
| Price read | 6 December 2026, https://developers.openai.com/api/docs/pricing |
| gpt-5-mini | USD 0.25 per 1M input tokens, USD 2.00 per 1M output tokens (output includes reasoning tokens) |
| gpt-4.1-mini | USD 0.40 per 1M input tokens, USD 1.60 per 1M output tokens |
| Run log | `logs/run_log.jsonl` (summary: `python scripts/cost_from_log.py`) |

## Tokens per question (estimate before the real run)
The input is the prompt (about 900 tokens) plus the product's payload: changed items, their price changes and the
remarks. Measured payload size for the 12 products: 15,600 to 22,500 characters, which is about 4,000 to 5,600 tokens.
So input is **about 6,000 tokens**. The answer is about 1,000 tokens of JSON, plus reasoning tokens for `gpt-5-mini`
(`reasoning_effort=low`), so output is **about 2,500 tokens**.

## Cost
| | gpt-5-mini | gpt-4.1-mini |
| --- | --- | --- |
| One question | 6,000 × 0.25/1M + 2,500 × 2.00/1M = **USD 0.0065** | 6,000 × 0.40/1M + 1,000 × 1.60/1M = **USD 0.0040** |
| A month at 100 questions | **USD 0.65** | USD 0.40 |
| A month at 500 questions | USD 3.25 | USD 2.00 |

**Why 100 questions a month:** 12 products. Questions bunch around the yearly price round (January) and mid-year
changes. Assume each product is asked about 2 to 3 times a month by distributors or sales, plus repeats after a re-export:
about 100. Even 5 times that costs under USD 4 a month. Answers are cached per product until the files are reloaded, so
asking the same product twice costs once. `DAILY_AI_CALL_LIMIT` (default 200) caps the spend at about USD 1.30 a day.

## Check against the run log
After running `python scripts/evaluate.py --models gpt-5-mini gpt-4.1-mini`, run `python scripts/cost_from_log.py` and
copy the table here:

| Model | Questions (calls) | Tokens in per question | Tokens out per question | Seconds per question | USD per question |
| --- | --- | --- | --- | --- | --- |
| gpt-5-mini | _fill from log_ | | | | |
| gpt-4.1-mini | _fill from log_ | | | | |

If the logged cost per question differs from the estimate above by more than about 20%, explain why here (most likely:
more reasoning tokens than assumed).
