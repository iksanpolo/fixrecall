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

## Two more screens to explore

1. Open **How It Works & Math**. Move the probability slider and compare the expected cost of a wrong answer with the cost of review. The examples explain a rule. They do not measure a real customer's probability.
2. Open **Live Meko Hook** on [GitHub Pages](https://iksanpolo.github.io/fixrecall/). Publish the example, replace it, then close or escalate SIM-101. Download JSON and CSV before leaving. This exercise runs entirely in the browser.

## Private sandbox with live Meko

Use a fresh test database. Refresh status and check for a successful probe. Run Quickstart and confirm an active revision and a recorded reply. Test tenant isolation. Expect an owner hit and no peer hit for that revision. A missing owner hit makes the test inconclusive.

Select that revision as the parent in Step A. Keep csv-export, v2 and cloud. Enter “Enable background exports for Cloud v2” and publish. Refresh until the replacement is active. Check that LIVE-101 is affected, add a synthetic note and choose Close review or Escalate. Reload to verify the decision persists. Both actions record a final local decision and send no messages. Run isolation again before exporting to include the latest check in JSON. CSV contains the case rows. Keep notes free of personal data.
