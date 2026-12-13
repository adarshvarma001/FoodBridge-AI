---
name: foodbridge-deliver
description: Prepare a FoodBridge AI Git checkpoint, pull request, or development handoff by reviewing changes and backup safety, with explicit approval required for commits and pushes.
---

# FoodBridge delivery

Read root `AGENTS.md` and establish the requested checkpoint or handoff scope.
Prepare a concrete reviewable result before requesting any missing approval.

## Review the repository
- Confirm root `D:\FY Project`, branch, remotes, Git status, and changed files.
- Expected repository: `adarshvarma001/FoodBridge-AI`; verify rather than assume.
- Review staged and unstaged diffs, untracked files, and relevant ignore rules.
- Confirm there are no unintended application, dependency, model, or generated changes.
- Check candidates for credentials without printing secret values.
- Stop delivery if a real secret or unresolved repository conflict is found.
- Exclude `.env` credentials, virtual environments, caches, logs, and private dumps.
- Preserve manifests, lockfiles, migrations, safe templates, and academic documentation.
- Check essential urgency and NGO demand artifacts are retained.
- Review file sizes against GitHub's individual-file limit before staging artifacts.
- Explain Git LFS or a separate backup if an essential artifact cannot fit safely.

## Prepare the handoff or checkpoint
- Summarize behavior changes, validation totals, blockers, and limitations concisely.
- Distinguish tests run now from previous checkpoint evidence.
- Require explicit approval before committing or pushing; a handoff request alone is insufficient.
- Existing approval applies only within its stated checkpoint and action scope.
- For an approved push, fetch and check remote history before proceeding.
- If remote commits are absent locally, stop and report instead of overwriting them.
- Review the staged list and diff before an approved commit.
- Never force push or rewrite existing history to deliver a checkpoint.

## Verify approved delivery
- Report the commit hash and GitHub commit URL after an approved commit.
- After an approved push, verify the live remote branch points to that commit.
- Confirm required source, migrations, and model artifacts in the delivered tree.
- Report final working-tree status and any intentionally excluded artifacts.
