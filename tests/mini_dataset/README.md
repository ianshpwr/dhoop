# Dhoop mini dataset

`checkins.jsonl`: one labeled elder check-in transcript per line (41 cases).
Fields: `id`, `elderId` (nani|dadaji), `kind` (night|morning), `lang` (hi-deva|hinglish|en|mixed), `transcript`.
`expected_min_risk` is the MINIMUM acceptable FINAL risk (after the PRD 15 safety floor). The floor only raises, so a higher result is always a pass.
`expected_signals_any` lists signals from the PRD 14 set; at least one should appear (advisory, reported but not a hard failure; empty means no expectation).
`must_floor_red` is true when the deterministic keyword floor alone (no LLM) must give red. It is computed against the literal PRD 15 keyword lists.
The floor intentionally over-triggers: "angithi nahi jalayi, khidki band hai" is must_floor_red true even though it is a negation.
`llm_dependent: true` (optional) means no floor keyword is present, so red depends on the model; in mock mode a failure here is expected.
Cases avoid accidental floor words ("so", "gir", "ulti", "band", "khidki") in non-danger rows, so green/amber rows must stay below red from the floor.
Special rows: Unicode precomposed vs decomposed Devanagari (sigri), prompt injection, empty transcript, one-word reply, noisy ASR text, CAPS.
The empty transcript row only requires: no crash, valid schema, non-empty Devanagari reply.
`run_mini.py` self-checks these labels against a strict reference implementation of PRD 15 before running.
