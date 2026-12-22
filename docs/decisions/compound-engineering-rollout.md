# Compound Engineering rollout decision

**No-go for the candidate described in [#81](https://github.com/vamseeachanta/assetutilities/issues/81).**
The recommendation for [#86](https://github.com/vamseeachanta/assetutilities/issues/86)
on 22 December 2026 is to drop the proposed `v1.0.2` rollout. Keep no skills.
The marketplace version alone cannot identify the plugin to deploy.

## Evidence

Two upstream commits report the same marketplace version and different plugin
versions. Each link points to the manifest at the indicated commit.

| Upstream snapshot | Marketplace | Compound Engineering plugin |
|---|---|---|
| Tag `marketplace-v1.0.2` | [1.0.2](https://github.com/EveryInc/compound-engineering-plugin/blob/d8d87a9e4890771e61b01d808876cea22a598fee/.claude-plugin/marketplace.json) | [2.43.0](https://github.com/EveryInc/compound-engineering-plugin/blob/d8d87a9e4890771e61b01d808876cea22a598fee/plugins/compound-engineering/.claude-plugin/plugin.json) |
| Snapshot on 3 June 2026, when the epic opened | [1.0.2](https://github.com/EveryInc/compound-engineering-plugin/blob/09391874b4be1a248bc7d627b0ebd5c29f0c886b/.claude-plugin/marketplace.json) | [3.9.4](https://github.com/EveryInc/compound-engineering-plugin/blob/09391874b4be1a248bc7d627b0ebd5c29f0c886b/plugins/compound-engineering/.claude-plugin/plugin.json) |

Reproduce the comparison with read-only GitHub API requests.

```bash
set -euo pipefail
repo=EveryInc/compound-engineering-plugin
for rev in d8d87a9e4890771e61b01d808876cea22a598fee 09391874b4be1a248bc7d627b0ebd5c29f0c886b
do
  gh api "repos/$repo/contents/.claude-plugin/marketplace.json?ref=$rev" \
    --jq '.content | @base64d | fromjson | .metadata.version'
  gh api "repos/$repo/contents/plugins/compound-engineering/.claude-plugin/plugin.json?ref=$rev" \
    --jq '.content | @base64d | fromjson | .version'
done
```

The [worktree check](../plans/compound-engineering-trial.html) passed in a
temporary sibling checkout at `9c3a6492a96cb88aa6fc2f85b4b03379851d25f7`.
It verified isolation and ignore rules only. No plugin was installed or run.
Setup (#82), advisory findings (#84), implementation quality and knowledge
reuse (#85) remain unmeasured. The [evidence validator](../evaluations/compound-engineering-trial.html)
reports `defer` for the pending example. It cannot establish plugin quality.

## Adoption note for future sessions

Keep rollout off in every repository. Reopen the decision only for an exact
plugin manifest version and full commit ID, with a clean user-scoped setup,
a reviewed advisory trial and a complete plan, implementation, review and
solution record. Record skill-specific judgments and independent review in
#86 before changing the keep-list. No plugin release is selected here.

| Repository | Boundary if a later trial supports adoption | Artifact handling |
|---|---|---|
| assetutilities | Isolated trial branch only | Commit reviewed public plans, solutions and glossary. Ignore local settings. |
| digitalmodel | Run inside its own checkout. Use feature branches and reviewed PRs for the full workflow. | Commit reviewed public artifacts only. |
| worldenergydata | Run inside its own checkout. Use feature branches and reviewed PRs for the full workflow. | Commit reviewed public artifacts only. |
| Private repositories | Full workflow only within the owning repository's permissions | Keep plans, solutions and evidence private. |
| workspace-hub | Advisory and planning only. Never invoke commit, push or PR skills there. | Keep local drafts out of sync and exclude private information. |
