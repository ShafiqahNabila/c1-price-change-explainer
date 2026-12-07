# Cost estimate

| | |
| --- | --- |
| Model | `gpt-6-luna` (comparison model: `gpt-5.6-luna`), chosen in `LLM_MODEL` |
| Price read | 7 December 2026, https://developers.openai.com/api/docs/pricing |
| gpt-6-luna | USD 0.10 per 1M input tokens, USD 0.50 per 1M output tokens (output includes reasoning tokens) |
| gpt-5.6-luna | USD 0.20 per 1M input tokens, USD 1.20 per 1M output tokens (price after the 30 July 2026 cut) |
| Run log | `logs/run_log.jsonl` (summary: `python scripts/cost_from_log.py`) |

## Tokens per question (estimate before the real run)
The input is the prompt (about 900 tokens) plus the product's payload: changed items, their price changes and the
remarks. Measured payload size for the 12 products: 15,600 to 22,500 characters, which is about 4,000 to 5,600 tokens.
So input is **about 6,000 tokens**. The answer is about 1,000 tokens of JSON, plus reasoning tokens for `gpt-6-luna`
(`reasoning_effort=low`), so output is **about 2,500 tokens**.

## Cost
| | gpt-6-luna | gpt-5.6-luna |
| --- | --- | --- |
| One question | 6,000 × 0.10/1M + 2,500 × 0.50/1M = **USD 0.0019** | 6,000 × 0.20/1M + 2,500 × 1.20/1M = **USD 0.0042** |
| A month at 100 questions | **USD 0.19** | USD 0.42 |
| A month at 500 questions | USD 0.93 | USD 2.10 |

**Why 100 questions a month:** 12 products. Questions bunch around the yearly price round (January) and mid-year
changes. Assume each product is asked about 2 to 3 times a month by distributors or sales, plus repeats after a re-export:
about 100. Even 5 times that costs under USD 4 a month. Answers are cached per product until the files are reloaded, so
asking the same product twice costs once. `DAILY_AI_CALL_LIMIT` (default 200) caps the spend at about USD 0.40 a day.

## Check against the run log
After running `python scripts/evaluate.py --models gpt-6-luna gpt-5.6-luna`, run `python scripts/cost_from_log.py` and
copy the table here:

| Model | Questions (calls) | Tokens in per question | Tokens out per question | Seconds per question | USD per question |
| --- | --- | --- | --- | --- | --- |
| gpt-6-luna | _fill from log_ | | | | |
| gpt-5.6-luna | _fill from log_ | | | | |

If the logged cost per question differs from the estimate above by more than about 20%, explain why here (most likely:
more reasoning tokens than assumed).
