---
name: github
description: Push, pull or sync a git repository with GitHub when the owner asks ("push Xyro to GitHub", "update GitHub", "pull the latest", "sync my game repo"). Covers Xyro's own repository and any project folder. Uses the PC's existing git login; never force-pushes.
---

# Pushing and pulling with GitHub

The PC is already logged in to GitHub (git and the `gh` command), so `git push` works from PowerShell.
Every command still asks the owner first; say in one line what the push will send.

## Xyro itself
Xyro's folder is `C:\Users\Other user\Desktop\Xyro`. Its work happens on the local branch `xyro-engine`;
GitHub's main branch is `main` (that's what people see, and what the GitHub agent runs from).

Run these one at a time with `run_command` (`cwd` = Xyro's folder), stopping at the first problem:

1. `git status --short` — if anything is uncommitted, tell the owner and stop (don't commit for them
   unless they asked).
2. `git fetch origin`
3. `git log --oneline xyro-engine..origin/main` — changes on GitHub that this PC doesn't have yet (for
   example a pull request the owner merged). If there are any: `git merge --no-edit origin/main`.
   If the merge reports a conflict, run `git merge --abort` and tell the owner which files clash.
4. `git log --oneline origin/main..xyro-engine` — what will be sent. If nothing, say GitHub is already
   up to date and stop.
5. `git push origin xyro-engine:main`
6. Report: how many changes went up, and the last one's title.

## Any other repository (a game, a project folder)
Same steps in that folder, with its own branch names: `git branch --show-current` gives the local
branch; push it to the same name on GitHub (`git push origin <branch>`), or to `main` only if the owner
says so.

## Never
- `git push --force` (or `-f`), `git reset --hard`, deleting branches, or rewriting history.
- Pushing files that hold keys or passwords (`.env`, `api-keys.json`, anything under `.xyro`). If
  `git status` shows one about to be committed, stop and tell the owner.
- Merging pull requests on GitHub for the owner: that's their review.
