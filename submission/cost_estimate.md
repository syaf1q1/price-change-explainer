# Cost estimate

## Prices used

OpenAI API standard prices, read on **7 December 2026** from https://developers.openai.com/api/docs/pricing
(the page has no "last updated" date). USD per 1 million tokens:

| Model | Input | Cached input | Output |
| --- | --- | --- | --- |
| gpt-4.1-mini (default) | 0.40 | 0.10 | 1.60 |
| gpt-5.6-luna (compared) | 0.20 | 0.02 | 1.20 |

Prices change: check the page again before you rely on these figures. The program writes the cost of every call to the
run log using `LLM_PRICE_IN_PER_MTOK` and `LLM_PRICE_OUT_PER_MTOK`, so update those two settings when the price changes.

## Tokens per question (measured)

From [logs/run_log.jsonl](../logs/run_log.jsonl): 6 evaluation questions per model on the full legacy data
(products with 15 to 17 changed items, 34 to 59 remarks). One question is one AI call.

| Model | Calls | Input tokens (average) | Output tokens (average) | Time (average / slowest) |
| --- | --- | --- | --- | --- |
| gpt-4.1-mini | 6 | 11,701 | 1,453 | 19.2 s / 25.6 s |
| gpt-5.6-luna | 6 | 11,700 | 2,972 | 26.9 s / 31.1 s |

## Cost per question

No cached-input discount is assumed, so these figures are on the high side.

| Model | Input | Output | **Per question** |
| --- | --- | --- | --- |
| gpt-4.1-mini | 11,701 × 0.40 / 1M = $0.00468 | 1,453 × 1.60 / 1M = $0.00232 | **$0.0070 (about RM 0.03)** |
| gpt-5.6-luna | 11,700 × 0.20 / 1M = $0.00234 | 2,972 × 1.20 / 1M = $0.00357 | **$0.0059 (about RM 0.03)** |

The ringgit figures assume about RM 4.2 to the US dollar.

Asking again for the same product in the same session costs nothing, because the answer is kept. **Ask the AI again**
(`?fresh=1`) makes a new call.

## Cost per month

Assumption: 22 working days a month.

| Use | Questions a month | gpt-4.1-mini | gpt-5.6-luna |
| --- | --- | --- | --- |
| Light: 2 people, 5 questions a day each | 220 | $1.54 | $1.30 |
| Normal: 5 people, 10 questions a day each | 1,100 | $7.70 | $6.49 |
| Heavy: 20 people, 10 questions a day each | 4,400 | $30.80 | $25.96 |
| Worst case: one copy hits its daily cap (300 calls) every day | 6,600 | $46.20 | $38.94 |

The daily cap (`LLM_DAILY_CALL_LIMIT`, 300 by default) sets the most one installed copy can spend. A runaway loop or
a curious user cannot cost more than about **$2.10 a day** per copy with gpt-4.1-mini. After the cap is reached, the
program answers without AI until the next day.

## Other costs

- **Hosting:** none. The program runs on the user's own Windows PC.
- **Building the installer:** free GitHub Actions minutes on a public repository.
- **Evaluation:** one full run (6 questions × 2 models) costs about $0.08.
- **Not included:** the user's time, and code signing (about $100 to $400 a year if the company wants to remove the
  "Windows protected your PC" warning).

## Which model

Both models scored the same on the evaluation (see [evaluation.md](evaluation.md)). gpt-5.6-luna is about 16% cheaper,
but about 8 seconds slower per answer and writes twice as many output tokens. The default stays **gpt-4.1-mini**,
because the user waits for the answer and the difference is under a tenth of a US cent per question. To switch,
change the model in **Settings**, or set `LLM_MODEL` together with the two price settings.
