# Azure application change plan

Status: Complete (authorized by the user's request on 2026-09-10)

## Mode

MODIFY the existing local, single-user React/FastAPI workspace. It continues to use the user's existing Azure OpenAI endpoint and deployments. No Azure resources or cloud deployments are created or changed.

## Implemented revision

1. Replaced whole-document comparison with a semantic review of added, modified, and removed fields. Each change has its own accept/reject decision, and only accepted changes are applied.
2. Kept complete URS output for the first draft. Follow-up URS prompts use a validated, whitelisted patch schema tied to stable requirement IDs.
3. Added UI context to chat. Opening AI from a section or requirement automatically sends that target, so instructions such as “make this measurable” resolve against the open item.
4. Added multiple-file drag/drop, per-source inclusion controls, exact excerpt IDs, and source exclusion from the model retrieval query.
5. Added a queued Azure connection check and an opt-in fictional live first-draft regression test. Dictation remains dependent on `AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT`.
6. Added a Puppeteer browser regression covering project creation, upload, prompt, proposal review, manual edit, and export with an isolated database and deterministic fixture worker.
7. Removed the external font request, added retained-audio deletion, displayed specific job progress, and linked assistant evidence citations to their exact excerpt.

## Validation

- 21 deterministic backend/API tests pass; the separate live test completed against the configured Azure text deployment.
- The production TypeScript/Vite build passes.
- The isolated browser journey passes end to end.
- Secrets remain server-side in `.env`; tests and live validation use isolated temporary project storage.
