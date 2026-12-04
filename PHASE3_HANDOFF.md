# Phase 3 runtime handoff

Merge these files into the repository root, without overwriting a teammate's existing changes. Existing baseline.joblib is required and is not included. Use the same scikit-learn version as training (1.7.2 in the user's run). Never load an untrusted joblib artifact.

Install missing dependencies: `python -m pip install pymupdf pytest`

Run from repository root: `python -m pytest -q tests/unit/test_phase3_runtime.py`

Example for the gateway developer:

```python
from backend.app.services.ingestion import text_chunks
from backend.app.services.injection_detector import InjectionDetector

# Instantiate once at startup. If unavailable, protected processing must fail closed.
detector = InjectionDetector()
# Use a server-assigned unique source ID for each document/request.
chunks = text_chunks('Routine maintenance record', 'ticket', 'demo-001')
scores = detector.predict([c.text for c in chunks])
for chunk, score in zip(chunks, scores):
    # Provisional routing only, using the frozen binary threshold.
    candidate = 'review' if score >= detector.binary_threshold else 'allow_candidate'
    # Pass to the gateway's access, DLP and policy checks; no automatic admission.
```

For TXT/JSON logs use `log_chunks`; for PDF bytes use `pdf_chunks`. For integration events, `text_chunks` requires `external_event_id`. The caller must validate the integration identity and persist deduplication by authenticated source plus external event ID. Authentication, role/asset scope checks, indexing, audit and final security decisions are not implemented here. Batch parsing rejects the entire batch if a record is invalid; per-record partial acceptance is a later integration task. PDF scanning covers extracted text only, not visual content; pages with no text are rejected. The initial character-based chunking is bounded and overlapping, but chunk-level model performance is not yet independently validated. Limits are provisional. Use HTTP request limits and isolated bounded processing for untrusted uploads at the API boundary.

The existing 0.60 binary threshold is not a calibrated probability or a validated review/block policy. Do not tune it on the public test or industrial toy suite. The classical model is a provisional deployment candidate, not proof of security. Use a separate validation set for any threshold changes and a new independent held-out set for final evaluation. The existing reported industrial results are text-level, not whole-gateway results.
