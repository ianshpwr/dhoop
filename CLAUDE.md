# Dhoop — Cold-Night Guardian

Read `PRD.md` (text export of the PRD). It is the spec. The overrides below take precedence over the PRD.

## Overrides to the PRD (decided by the project owner, 2026-12-20)

1. **No Amazon Bedrock, no Claude models.** The LLM step (PRD §11, §14, F4) calls **OpenRouter** (`https://openrouter.ai/api/v1/chat/completions`, OpenAI-compatible) with **free open-weight models only**:
   - Primary: `google/gemma-4-31b-it:free`
   - Fallback chain, in order: `google/gemma-4-26b-a4b-it:free` → `z-ai/glm-5.3:free` → safe default (amber + generic warm Hindi reply), then the §15 keyword safety floor always runs on top.
   - Env vars: `OPENROUTER_API_KEY`, `MODEL_ID` (primary), `MODEL_FALLBACKS` (comma-separated). Use `response_format: {"type":"json_object"}`, temperature 0.2, max_tokens 400. Retry-once-then-next-model on bad JSON, HTTP 429 or 5xx. Timeout per call ~20 s.
   - Call it with Python stdlib `urllib.request` only — no `requests`/`openai` packages, so the Lambda has zero dependencies.
   - Never log the API key. Read it from env only.
2. AWS services in use (9): Lambda, Transcribe, Polly, DynamoDB, S3, EventBridge Scheduler, SNS, Amplify Hosting, SAM. No Bedrock IAM permissions.
3. Seed (PRD §12): family `sharma`, email `monkeydturture@gmail.com`, elders `nani` (Lucknow) and `dadaji` (Amritsar), phones are obvious placeholders `+910000000001` / `+910000000002`, threshold 8 °C.
4. Everything must be runnable and testable **locally without AWS credentials**: storage/voice/LLM layers must have a local or mock mode selected by env (e.g. `DHOOP_LOCAL=1`: in-memory/JSON-file store, no Transcribe/Polly, mock LLM unless `OPENROUTER_API_KEY` is set).
5. Original code only. Borrowing small open-source snippets is allowed only with a compatible license and a source comment. Do not copy from other hackathon projects.

## Conventions
- Python 3.12, boto3 only (it ships in the Lambda runtime), region `us-east-1`.
- Frontend: Vite + React + TypeScript + Tailwind. Design per PRD §16.
- CORS only in the Function URL config (SAM template), never in code (PRD §17 "CORS trap").
- Tests: `pytest` in `backend/tests/`, mini dataset in `tests/mini_dataset/`.
