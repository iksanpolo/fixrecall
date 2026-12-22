# A corrected export workaround | 4 min 30 sec

| Time | Screen and action | Narration |
|---|---|---|
| 0:00–0:30 | Overview | A large CSV export timed out. Support previously recommended monthly batches. Cloud v2 now has a background job. Which earlier replies actually need attention? This is a saved synthetic run. |
| 0:30–1:10 | Open FR-1036 | This trace records use of the old guidance on cloud v2. The risk margin was not measured in this replay. A missing score must not be invented. |
| 1:10–1:50 | Correction Review | Compare the old instruction with the replacement and check its scope. The API checks the active source again at reply confirmation. Run live_check.py before presenting to verify a stale draft fails. |
| 1:50–2:40 | Resolution Impact Map | FR-1036 is confirmed. FR-1048 is local and outside the changed deployment. FR-1012 lacks evidence, so we cannot confidently exclude it. FR-1060 illustrates the later cloud decision. |
| 2:40–3:25 | Open FR-1012 | Choose escalation and enter “Verify version and original reply before contacting the customer.” Save and reopen the trace. The local disposition persists. Nothing is sent. |
| 3:25–4:05 | Overview, export metrics | Each arm saw 120 distinct cases three times. SQL and Meko made the same decisions in the controlled run. SQL was faster. We count clarification and review separately from automatic answers. |
| 4:05–4:30 | Return to the map | Ask the viewer to identify one excluded ticket and explain why. The next test needs unseen SaaS cases, real review effort and evidence of how often the system should defer. |

Use a fresh demo database for a new presentation. If live checks fail, show the saved replay with its label and disclose the failed check.
