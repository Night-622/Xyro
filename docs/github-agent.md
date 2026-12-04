# Xyro on GitHub

Comment on an issue or pull request in this repository:

```
@xyro <code> fix the double-jump bug in PlayerController.lua
@xyro <code> /pro refactor the shop so prices come from one table
```

The full Xyro works on it on the owner's PC, in a fresh checkout of the repository. When it finishes it
opens a pull request with its changes (or, asked on a pull request, adds a commit to it) and replies in the
thread. Follow-up comments on the same issue continue the same Xyro chat. A model can be chosen with its
command right after the code (`/nano`, `/xyro`, `/pro`, `/max`, `/ultra`, or a model's own name such as
`/elara`); the default is Xyro (Elara).

## How it works
- `.github/workflows/xyro-agent.yml` runs on `issue_comment` and only for comments by the repository's
  **owner** that mention `@xyro`. The job runs on a self-hosted runner labelled `xyro` (the owner's PC).
- `integrations/github/xyro_agent.py` checks the code, asks Xyro through its API (`/v1/xyro/chat`, with
  `questions: false` because nobody can click answers there), then commits, pushes and opens the pull
  request with the job's `GITHUB_TOKEN`.
- Its settings live only on the PC, in the runner's `.env` file: `XYRO_API_KEY` (a key with the
  **Trusted** policy, made on the site), `XYRO_CODE`, `XYRO_PYTHON` (Xyro's Python), `XYRO_SITE`.
  Deletes and changes to Xyro itself still wait for approval on the site.

## Needs
- The PC on, with Xyro running (`Start Xyro.bat`) and the runner running (it starts when you sign in).
- One job at a time; others wait their turn.

## Safety
A public repository with a self-hosted runner can be attacked through pull requests from strangers whose
workflows would run on the PC. This repository is set so workflow runs from outside contributors always
need the owner's approval: never approve a run on a stranger's pull request. Comments only start Xyro when
they come from the owner's account; the code is an extra check, but comments are public, so it stops being
secret once used.
