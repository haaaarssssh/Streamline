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

**7. How does the benchmark work, and what is Pass@k?**
The 40 held-out tasks (the same set the contamination check protects) each have a function name and tests. A model gets only the instruction. I pull the code out of its reply, grade it in CodeJudge, and label each attempt `pass`, `syntax`, `runtime` or `wrong_answer`. With n attempts and c correct on a task, Pass@k = 1 - C(n-c, k) / C(n, k): the probability that at least one of k sampled attempts passes. It is unbiased and uses all n attempts, unlike "try k times once". Example: 5 attempts, 2 correct gives Pass@1 = 0.4 and Pass@3 = 0.9 (tested). Mock models make the harness testable offline; for the real runs I used local qwen2.5-coder:7b and Groq's gpt-oss-120b through LiteLLM. Results on 10 hard tasks x 3 attempts: qwen 0.833 Pass@1 (its failures were real bugs: an empty-string crash, a missing import, a non-lowercased word count), gpt-oss-120b 1.0. That is 30 attempts per model, so it is a smoke test, and these tasks are too easy to separate strong models.

**8. What are the limitations, and what would you do with more time?**
Limitations: synthetic data where I wrote both the planted problems and the detectors, so matching counts show consistency, not real-world accuracy; regex PII is heuristic; "passes its own tests" is a weak correctness signal; licences are trusted from metadata; reviewer identity is not authenticated; thresholds are hand-picked; the benchmark is small, saturated and noisy (qwen went 0.967 to 0.833 between identical runs), and latency for the API model includes rate-limit waits. With more time: real data and measured precision/recall per detector; MinHash/LSH for near-dups at scale; an NER-based PII detector; harder, more varied benchmark tasks with more attempts and confidence intervals; verifying licences upstream; signed review decisions with an audit log; incremental runs; and parallel sandbox grading once the code is covered by more tests.
