# Review follow-ups: deploy-pipeline

- [x] **F6** — **Closed 2026-12-31: waived by the owner. No evidence was recorded and none is required; the items below are kept for history only.** `context/archive/2026-08-25-deploy-pipeline/plan.md` (Progress 4.4-4.8) and `context/deployment/deploy-plan.md` section 9.
  - **Fix**: Record the operator's evidence for rows 4.4-4.8 in the plan's `## Addenda`, then tick the matching runbook checklist items.
  - **Reason not applied**: It needs facts only the operator and Railway have. The review does not invent evidence.
  - **Already confirmed from the public GitHub Actions API on 2026-12-31**:
    - Run [32976325046](https://github.com/patryk-plonka/azure-oracle/actions/runs/32976325046), SHA da72575, 2026-08-26 13:47 UTC: quality passed, deploy job failed.
    - Run [32981809702](https://github.com/patryk-plonka/azure-oracle/actions/runs/32981809702), SHA 0ba31d5, 2026-08-26 14:41 UTC: passed.
    - Run [32992303102](https://github.com/patryk-plonka/azure-oracle/actions/runs/32992303102), SHA 4d2fbc1, 2026-08-26 17:07 UTC: passed.
    - No evidence artifact is listed for any of the three runs.
  - **Still needed from the operator**:
    - 4.4: Railway deployment ID and status for the first canary, plus the `/version` SHA and `/health` status seen.
    - 4.5: which run was the second canary, and confirmation from the Railway deployment list of one deployment per push.
    - 4.6: which failure was the controlled one, and whether da72575 is meant.
    - 4.7: rollback drill date, deployment IDs before and after, `/health` result, and the migration caveat.
    - 4.8: confirmation that Actions and Railway logs were reviewed for secrets.
