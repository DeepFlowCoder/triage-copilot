| Draft model | Prompt | Delivered | Faithful drafts, of those judged (95% CI) | Faithful, of 100 complaints (95% CI) | Supported claims | US$ per 1,000 drafts | Seconds per draft |
|---|---|---:|---|---|---:|---:|---:|
| claude-haiku-5-5 | agent_v1 | 100/100 | 8/100 (4% to 15%) | 8/100 (4% to 15%) | 380/585 | 2.20 | 11.5 |
| claude-haiku-5-5 | agent_v2, verified by gemini-3.1-flash-lite | 100/100 | 59/100 (49% to 68%) | 59/100 (49% to 68%) | 446/492 | 3.92 | 16.1 |
| gemini-3.1-flash-lite | agent_v1 | 98/100 | 14/98 (9% to 23%) | 14/100 (9% to 22%) | 332/494 | 3.80 | 6.7 |
| gemini-3.1-flash-lite | agent_v2, verified by claude-haiku-5-5 | 100/100 | 79/100 (70% to 86%) | 79/100 (70% to 86%) | 413/436 | 5.45 | 13.2 |
| gpt-6-luna | agent_v1 | 100/100 | 83/100 (74% to 89%) | 83/100 (74% to 89%) | 441/458 | 1.29 | 13.9 |
| gpt-6-luna | agent_v2, verified by gemini-3.1-flash-lite | 100/100 | 97/100 (92% to 99%) | 97/100 (92% to 99%) | 390/393 | 1.94 | 12.8 |
