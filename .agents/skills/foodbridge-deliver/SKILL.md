---
name: foodbridge-deliver
description: Prepare a local FoodBridge AI development handoff or an explicitly authorized Git checkpoint or pull request after final verification. Never infer Git mutation or GitHub update approval from task completion.
---

# FoodBridge delivery

Read root `AGENTS.md` and establish the requested checkpoint or handoff scope.
All development is local by default; completing a task does not authorize Git changes.

## Authorization boundary
- Do not automatically stage, commit, push, create branches, or open pull requests.
- Git status, diff, log, and other read-only inspection commands are allowed.
- After each task, run relevant local verification and report the result.
- GitHub updates require explicit user checkpoint authorization following final verification.
- Prefer the major checkpoint after the complete project passes final end-to-end testing.
- Without checkpoint authorization, finish with a local report and leave changes unstaged.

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
- Never interpret task completion, passing checks, or a handoff request as authorization to push.
- Require explicit authorization for staging, committing, pushing, branch creation, or opening a PR.
- Approval applies only to its stated checkpoint and actions; earlier approvals do not carry forward.
- For an approved push, fetch and check remote history before proceeding.
- If remote commits are absent locally, stop and report instead of overwriting them.
- Stage only authorized files and review the staged list and diff before an approved commit.
- Never force push or rewrite existing history to deliver a checkpoint.

## Verify approved delivery
- Report the commit hash and GitHub commit URL after an approved commit.
- After an approved push, verify the live remote branch points to that commit.
- Confirm required source, migrations, and model artifacts in the delivered tree.
- Report final working-tree status and any intentionally excluded artifacts.
