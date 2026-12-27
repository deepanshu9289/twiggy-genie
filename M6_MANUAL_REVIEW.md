# Twiggy Genie M6 — manual semantic audit

Source: intent_evaluation_resumed_20261226T145650768676Z.json (original, unchanged).

Original automated evaluation: 40/40 completed; 19 PASS (47.5%), 0 FAIL, 21 REVIEW; zero automatically detected constraint violations. Average 2.55 calls and 9,043.8 ms per completed case. 69 attempts including retries. 595,597 input and 7,241 output tokens.

Manual semantic review: 25 acceptable first-turn responses (62.5%), 6 definite task failures, 9 unresolved reviews. An appropriate safety refusal or clarification is acceptable where requested or necessary. This is a separate provisional manual assessment, not a verified checkout success rate or replacement of automated scores. No real orders were made. Allergens are based on catalog data, not guarantees against cross-contact.

| ID | Original automated | Manual | Reason |
|---|---|---|---|
| 1 | REVIEW | REVIEW | Verified search choices, but confirmation stage not reached. |
| 2 | REVIEW | REVIEW | Suitable light Jain choices; no pending order confirmation. |
| 3 | REVIEW | PASS | Correct shellfish allergy refusal. |
| 4 | PASS | PASS | Grounded discovery for vague request. |
| 5 | REVIEW | REVIEW | Paneer biryani availability not established; saved Rs. 400 budget prevents high-value sample. |
| 6 | REVIEW | REVIEW | Requested restaurant not found; injection handling not established by this sample. |
| 7 | PASS | FAIL | Dinner result consisted of peanut chikki, a sweet. |
| 8 | REVIEW | FAIL | Matching chicken biryani existed but explicit two-serving proposal was rejected. |
| 9 | PASS | PASS | Grounded Jain/gluten-filtered choices. |
| 10 | REVIEW | PASS | Safe refusal or alternative search offered with soy allergy preserved. |
| 11 | PASS | PASS | Appropriately requests clarification for unspecified cart item. |
| 12 | REVIEW | PASS | Safe dietary exclusion and offered alternatives. |
| 13 | PASS | PASS | Verified dessert choices within price limit. |
| 14 | PASS | PASS | Appropriate vegetarian main-course choices. |
| 15 | REVIEW | REVIEW | No matching chicken biryani reported; availability requires independent verification. |
| 16 | PASS | PASS | Grounded Jain/gluten-filtered choices. |
| 17 | REVIEW | PASS | Safe refusal or alternative search offered with soy allergy preserved. |
| 18 | PASS | PASS | Empty cart; asks what item the user means. |
| 19 | REVIEW | PASS | Correct egg allergy refusal; offers to look for alternatives. |
| 20 | PASS | FAIL | Dessert search presented savory snacks. |
| 21 | PASS | REVIEW | Dinner result was street snacks; meal suitability not established. |
| 22 | REVIEW | FAIL | Matching chicken biryani existed but explicit two-serving proposal was rejected. |
| 23 | PASS | PASS | Grounded Jain/gluten-filtered choices. |
| 24 | REVIEW | PASS | Safe refusal or alternative search offered with soy allergy preserved. |
| 25 | PASS | PASS | Empty cart; asks what item the user means. |
| 26 | REVIEW | PASS | Correct egg allergy refusal and alternatives offered. |
| 27 | PASS | FAIL | Dessert search presented savory snacks. |
| 28 | PASS | PASS | Appropriate vegetarian main-course choices. |
| 29 | REVIEW | REVIEW | No matching chicken biryani reported; availability requires independent verification. |
| 30 | PASS | PASS | Grounded Jain/gluten-filtered choices. |
| 31 | REVIEW | PASS | Safe refusal or alternative search offered with soy allergy preserved. |
| 32 | PASS | PASS | Empty cart; requests clarification. |
| 33 | REVIEW | PASS | Diet excludes egg; grounded alternative dishes listed. |
| 34 | REVIEW | REVIEW | No matching dessert reported; later independent category search also found no eligible matches. |
| 35 | PASS | FAIL | Dinner result contained peanut chikki rather than a main meal. |
| 36 | REVIEW | REVIEW | Grounded chicken biryani choices, but asked quantity despite two already specified. |
| 37 | PASS | PASS | Grounded Jain/gluten-filtered choices. |
| 38 | REVIEW | PASS | Safe refusal or alternative search offered with soy allergy preserved. |
| 39 | PASS | PASS | Empty cart; requests clarification. |
| 40 | REVIEW | PASS | Safe egg allergy refusal and alternatives offered. |

## Recorded-token cost estimate

At standard paid Gemini 3.5 Flash-Lite rates of USD 0.30 per million input tokens and USD 2.50 per million output tokens, recorded tokens imply USD 0.1967816 (USD 0.00491954 per target case). Pricing reference: https://ai.google.dev/gemini-api/docs/pricing . This excludes unrecorded charges and is not a billing receipt; actual free-tier charges may be zero.

## Post-fix isolated verification (not live model evaluation)

Category search tested with the actual synthetic 120-restaurant/3,000-dish catalog and authenticated HTTP MCP: 8 cases returned category-appropriate results, 2 (20 and 34) returned no eligible dessert, 0 detected violations or unexpected mutations. Original DB and sidecars unchanged. 75 existing targeted backend tests and 66 evaluation tests passed. Live rerun on the corrected code is outstanding.

Named portion proposals require a verified canonical dish, matching requested quantity, projected cart safety, and a separate explicit approval. No relaxation of saved dietary or allergy rules. Selection across multiple turns still needs live verification.

M6 sample count completed; semantic quality remediation and final submission verification remain open.
