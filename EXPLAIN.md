# OriginFlow-lite: interview Q&A

**1. What is data provenance and what does each record carry?**
The record's origin and history: `source`, `owner`, `license_id`, `permitted_usage`, a `content_hash`, an ordered `transformation_history`, `reviewer_id`, `approval_status`, `dataset_version` and `quality_metrics`. If someone asks "where did this training example come from, may we use it, and what was done to it?", the record answers without outside context.

**2. How does lineage work with hashing?**
`content_hash` is sha256 of the stripped instruction + solution. When a stage changes content (PII redaction, human correction) I recompute it and append `{step, before, after}` to the history. So the chain of hashes shows exactly which transformation produced the current content, and any silent edit would break the chain.

**3. How do you deduplicate, and why two methods?**
Exact: equal content hash, first occurrence wins; cheap and certain. Near: lowercase, tokenise on alphanumerics, Jaccard similarity of token sets >= 0.9, which sees through case, spacing and filler words. Parameter siblings like `add_3` and `add_4` score around 0.6-0.8, so they survive; the report matched the 10 planted near-duplicates exactly. It's O(n^2), fine for hundreds of records; at scale I'd use MinHash/LSH.

**4. What is dataset contamination and how do you check it?**
Training records that overlap the held-out eval set, which inflates benchmark scores. I compare each training record to the eval rows by normalised-instruction hash (exact) and Jaccard >= 0.85 on instruction + solution (similar). It runs before the dataset is written, so contaminated records never reach v1. Both flagged and approvable records are checked.

**5. How do you make the dataset versions reproducible?**
Output is sorted by `record_id`, serialised with sorted keys, and has no timestamps. The manifest stores the data file's sha256, a digest of the content hashes, the list of filters with counts, and the input file hashes. Running twice yields byte-identical files (there's a test), and changing the input changes the manifest.

**6. Describe the human-in-the-loop design.**
Records whose code fails in the sandbox are flagged, exported to CSV, and a reviewer fills `decision` (approve, reject, correct) plus `reviewer_id`. The importer refuses rows without a reviewer or a valid decision, re-runs corrected code in the sandbox before approving, re-scans it for secrets, and logs the decision in the record's history. v2 is written as a new version; v1 is untouched.

**7. What are the limitations?**
Synthetic data where I wrote both the problems and the detectors, so matching counts show consistency rather than real-world accuracy. Regex PII is heuristic. "Passes its own tests" is a weak correctness signal. Licences are trusted from metadata. Reviewer identity isn't authenticated. Thresholds were chosen by hand.

**8. What would you do with more time?**
Real data and measured precision/recall for each detector; MinHash/LSH for near-dups and contamination at scale; an NER-based PII detector alongside regex; verify licences against upstream sources; signed review decisions and an audit log; incremental runs instead of reprocessing everything; an n-gram contamination check against public benchmarks; and per-record quality scores to prioritise review.
