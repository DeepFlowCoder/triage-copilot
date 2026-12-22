| Model | Output | Set | n | Accuracy % (95% CI) | Macro F1 % (95% CI) | Valid JSON % | US$ per 1,000 | p50 s | p95 s |
|---|---|---|---:|---|---|---:|---:|---:|---:|
| claude-haiku-5-5 | free text | bank | 2000 | 46.7 [44.5, 48.9] | 31.4 [28.6, 34.1] | 98.2 | 0.2433 | 1.79 | 2.87 |
| claude-haiku-5-5 | JSON schema, triage_v2 | bank | 2000 | 47.4 [45.1, 49.6] | 33.6 [30.6, 36.3] | 100.0 | 0.4718 | 1.49 | 2.79 |
| gemini-3.1-flash-lite | free text | bank | 2000 | 47.5 [45.1, 49.7] | 31.6 [29.1, 34.2] | 98.9 | 0.2323 | 0.79 | 2.28 |
| gpt-6-luna | free text | bank | 2000 | 45.8 [43.4, 47.8] | 31.5 [28.7, 33.9] | 95.5 | 0.1540 | 2.24 | 4.28 |
| gpt-6-luna | JSON schema, triage_v2 | bank | 2000 | 46.5 [44.1, 48.5] | 34.2 [31.1, 37.1] | 100.0 | 0.3058 | 1.98 | 4.01 |
| qwen3-4b-instruct-q4 | free text | bank | 2000 | 37.4 [35.2, 39.6] | 19.5 [17.2, 21.8] | 98.7 | 0.0000 | 24.65 | 37.00 |
| claude-haiku-5-5 | JSON schema, triage_v2 | validation | 999 | 43.2 [40.2, 46.4] | 32.4 [28.2, 36.0] | 100.0 | 0.4546 | 1.39 | 2.87 |
| gemini-3.1-flash-lite | free text | validation | 999 | 41.4 [38.3, 44.5] | 28.7 [24.9, 31.7] | 98.7 | 0.2220 | 0.82 | 2.91 |
| gpt-6-luna | JSON schema, triage_v2 | validation | 999 | 42.9 [40.0, 46.2] | 33.1 [28.9, 36.6] | 100.0 | 0.3031 | 2.06 | 4.21 |
| claude-haiku-5-5 | free text | gold | 200 | 50.5 [43.5, 57.5] | 32.3 [23.2, 39.9] | 99.0 | 0.2390 | 1.83 | 3.04 |
| claude-haiku-5-5 | JSON schema, triage_v2 | gold | 200 | 50.0 [43.0, 57.0] | 36.2 [25.6, 44.6] | 100.0 | 0.4682 | 1.52 | 2.74 |
| claude-sonnet-5-5 | free text | gold | 200 | 29.0 [23.0, 36.0] | 25.0 [17.4, 33.2] | 48.5 | 3.1991 | 1.55 | 2.54 |
| claude-sonnet-5-5 | JSON schema | gold | 200 | 52.5 [46.0, 59.0] | 34.5 [25.3, 43.2] | 100.0 | 3.7311 | 1.69 | 2.44 |
| gemini-3.1-flash-lite | free text | gold | 200 | 51.5 [44.5, 58.5] | 34.5 [26.4, 42.6] | 100.0 | 0.2274 | 0.82 | 1.90 |
| gemini-4-hydrogen | free text | gold | 200 | 51.5 [44.5, 59.0] | 30.5 [24.7, 37.9] | 100.0 | 9.2264 | 4.85 | 12.84 |
| gpt-6-2-sol | free text | gold | 200 | 50.0 [43.0, 57.0] | 33.7 [25.1, 41.9] | 100.0 | 1.7473 | 2.06 | 3.38 |
| gpt-6-luna | free text | gold | 200 | 46.5 [39.5, 53.5] | 31.2 [23.0, 39.0] | 97.5 | 0.1509 | 2.25 | 4.47 |
| gpt-6-luna | JSON schema, triage_v2 | gold | 200 | 54.0 [47.0, 61.0] | 34.7 [25.7, 42.3] | 100.0 | 0.3007 | 2.03 | 3.55 |
| qwen3-4b-instruct-q4 | free text | gold | 200 | 41.0 [34.5, 48.0] | 17.1 [14.0, 21.7] | 99.5 | 0.0000 | 23.39 | 37.17 |
| claude-haiku-5-5 | free text | gold_es | 200 | 48.5 [41.5, 55.5] | 32.1 [23.1, 40.8] | 99.5 | 0.2632 | 1.91 | 3.10 |
| claude-sonnet-5-5 | free text | gold_es | 200 | 30.5 [25.0, 36.5] | 25.0 [17.5, 32.2] | 53.0 | 3.5526 | 1.62 | 2.70 |
| claude-sonnet-5-5 | JSON schema | gold_es | 200 | 54.0 [47.0, 61.5] | 36.9 [27.6, 46.7] | 100.0 | 4.0307 | 1.72 | 2.33 |
| gemini-3.1-flash-lite | free text | gold_es | 200 | 49.0 [42.0, 56.0] | 31.4 [22.7, 38.9] | 99.5 | 0.2389 | 0.86 | 2.08 |
| gemini-4-hydrogen | free text | gold_es | 200 | 49.5 [42.5, 57.0] | 29.1 [23.1, 36.5] | 100.0 | 11.2447 | 5.64 | 13.20 |
| gpt-6-2-sol | free text | gold_es | 200 | 50.0 [43.0, 57.0] | 32.1 [23.9, 39.8] | 100.0 | 1.8402 | 2.01 | 3.24 |
| gpt-6-luna | free text | gold_es | 200 | 46.0 [39.5, 53.0] | 32.3 [23.1, 40.2] | 96.5 | 0.1621 | 2.35 | 4.38 |
| qwen3-4b-instruct-q4 | free text | gold_es | 200 | 39.0 [32.5, 45.5] | 16.1 [13.0, 20.3] | 99.5 | 0.0000 | 20.89 | 36.42 |

| Model | Output | Spanish drop, points (95% CI) | n |
|---|---|---|---:|
| claude-haiku-5-5 | free text | 2.0 [-1.0, 5.0] | 200 |
| claude-sonnet-5-5 | free text | -1.5 [-8.0, 5.0] | 200 |
| claude-sonnet-5-5 | JSON schema | -1.5 [-4.5, 1.5] | 200 |
| gemini-3.1-flash-lite | free text | 2.5 [0.0, 5.5] | 200 |
| gemini-4-hydrogen | free text | 2.0 [0.0, 4.5] | 200 |
| gpt-6-2-sol | free text | 0.0 [-3.5, 3.5] | 200 |
| gpt-6-luna | free text | 0.5 [-3.5, 4.5] | 200 |
| qwen3-4b-instruct-q4 | free text | 2.0 [-2.0, 6.5] | 200 |
