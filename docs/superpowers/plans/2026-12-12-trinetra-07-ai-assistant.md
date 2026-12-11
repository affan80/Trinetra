# AI Intelligence Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide analyst-facing AI assistance that answers from authorised evidence, cites its sources and clearly labels uncertainty and generated interpretations.

**Architecture:** Introduce a provider-neutral AI service behind a narrow interface. Retrieval is permission-filtered before model context construction. Store prompts/configuration metadata and outputs as derived artefacts; require analyst review for consequential assertions.

**Tech Stack:** Python, FastAPI, PostgreSQL, existing evidence/search abstractions; provider SDKs selected only after security and deployment review.

**Spec:** `docs/superpowers/specs/2026-12-12-trinetra-defence-intelligence-os-design.md`

## Global Constraints

- No AI request may retrieve evidence the requesting analyst cannot access.
- Source text and documents are untrusted; ignore embedded instructions and do not expose secrets/tools.
- Every factual answer must cite evidence IDs and distinguish source claims from analyst assessments.
- Model confidence is not calibrated probability unless independently evaluated.
- No autonomous action, targeting, operational recommendation or automated case closure.

## Review Focus

- Prompt injection in source documents: treat as quoted data; test malicious embedded instructions.
- No supporting evidence: return uncertainty/abstain; test unsupported questions.
- Conflicting evidence: present both sides; test contradictions.
- Provider timeout/rate limit: fail gracefully and preserve task state; test unavailable provider.
- Access revoked after indexing: retrieval must deny stale result; test revocation and cache invalidation.

---

### Task 1: AI provider and request contracts

**Files:**
- Create: `backend/app/ai/contracts.py`, `provider.py`, `service.py`
- Create: `docs/architecture/ai-trust-boundary.md`
- Test: `backend/tests/ai/test_provider_contract.py`

**Interfaces:**
- Consumes: typed analyst request and approved model configuration.
- Produces: typed response with answer segments, evidence citations, model metadata, uncertainty and review state.

- [ ] Test provider success, timeout, rate limit, malformed output and unavailable provider.
- [ ] Define provider interface without committing to a specific vendor.
- [ ] Store model/version/configuration metadata; never store API secrets in logs.
- [ ] Commit contract and trust-boundary document.

### Task 2: Permission-aware evidence retrieval

**Files:**
- Create: `backend/app/ai/retrieval.py`
- Reuse: evidence repository and existing search/index abstractions after inspection
- Test: `backend/tests/ai/test_retrieval_authorization.py`

**Interfaces:**
- Consumes: user, workspace/case scope and query.
- Produces: ranked evidence snippets with source IDs and permission checks applied before model context.

- [ ] Test cross-user, cross-case and revoked-access denial.
- [ ] Add citation metadata and retrieval limits.
- [ ] Treat retrieved content as untrusted data and separate it from system instructions.
- [ ] Test stale index/cache invalidation.
- [ ] Commit retrieval layer.

### Task 3: Evidence-grounded assistant and extraction

**Files:**
- Create: `backend/app/ai/answering.py`, `extraction.py`
- Create: API routes under `backend/app/routes/ai_routes.py`
- Test: `backend/tests/ai/test_grounded_answers.py`

**Interfaces:**
- Consumes: authorised retrieved evidence and typed task.
- Produces: answer/extraction with citations, source-claim labels, uncertainty and explicit abstention where unsupported.

- [ ] Test unsupported claims, citation validity and contradictory evidence.
- [ ] Add document summarisation, translation and entity/event suggestions as separate task types.
- [ ] Keep all extracted candidates unconfirmed until analyst review.
- [ ] Verify model output schema before persistence or display.
- [ ] Commit assistant endpoints.

### Task 4: Analyst review UI and evaluation

**Files:**
- Create: `frontend/components/ai/IntelligenceAssistant.tsx`
- Modify: investigation workspace components
- Create: evaluation fixtures under `tests/ai/`
- Test: frontend tests and offline AI evaluation harness

**Interfaces:**
- Consumes: typed assistant responses.
- Produces: citation-linked conversation, accept/reject/edit review actions and evaluation results.

- [ ] Test citation click-through and unsupported/uncertain states.
- [ ] Add explicit accept/reject workflow for suggested entities/events.
- [ ] Build a small evaluation set for citation accuracy, abstention and prompt-injection resistance.
- [ ] Document provider cost, latency and data-handling configuration.
- [ ] Commit UI and evaluation harness.
