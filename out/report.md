# OriginFlow-lite report

| Stage | In | Out | Change | Note |
|---|---:|---:|---:|---|
| ingest + provenance | 288 | 288 | +0 | 0 unparseable lines |
| license gate | 288 | 256 | -32 | missing/invalid licence or no training permission |
| schema validation | 256 | 251 | -5 |  |
| exact dedupe | 251 | 243 | -8 | sha256 of instruction+solution |
| near dedupe | 243 | 233 | -10 | Jaccard >= 0.9 on normalised tokens |
| PII / secrets redaction | 233 | 233 | +0 | 15 records redacted, 15 findings |
| code validation (CodeJudge) | 233 | 221 | -12 | 12 flagged for human review |
| contamination check | 221 | 206 | -15 | 15 records overlap the eval set (approvable and flagged both checked) |
| human review | 206 | 216 | +10 | approved=2, corrected_and_approved=8, rejected=2 |

## Summary

- **ingested rows**: 288
- **blocked by license**: 32
- **schema invalid**: 5
- **exact duplicates**: 8
- **near duplicates**: 10
- **records with PII**: 15
- **failed code (flagged)**: 12
- **blocked by contamination**: 15
- **approved (v1)**: 206
- **reviewer decisions**: {'corrected_and_approved': 8, 'rejected': 2, 'approved': 2}
- **approved (v2)**: 216
