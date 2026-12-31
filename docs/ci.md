# CI pipeline (T5.4)

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every pull request and on pushes to
`main`. It calls no paid service and needs no secret.

| §13.5 gate | Job | What runs |
|---|---|---|
| Formatting, lint, static typing | `checks` | `ruff format --check`, `ruff check`, `mypy` |
| Unit and integration tests | `checks` | `pytest`, with a real PostgreSQL and Redis; web tests and build |
| API schema check | `checks` | The API's description must equal `docs/openapi.json` |
| Agent regression tests | `checks` | The agent and workflow tests, with made-up model answers |
| Security scanning | `security` | `gitleaks` over the whole history, `pip-audit`, `npm audit` (high and above) |
| Docker image build | `image` | Builds the image, loads the app and worker, checks it is not root |

The agent tests show that the code around the model still behaves. They say nothing about the quality
of real model answers: that is `scripts/evaluate.py`, which costs money and is run by hand when a
prompt, model or agent changes.

## Blocking merges

A workflow only reports. GitHub refuses the merge once `main` is protected. In the repository on
GitHub, after the workflow has run once:

1. **Settings → Rules → Rulesets → New ruleset → New branch ruleset.**
2. Name it `main`, set **Enforcement status** to **Active**, and under **Target branches** choose
   **Include default branch**.
3. Turn on **Require a pull request before merging** (0 required approvals, as there is one author).
4. Turn on **Require status checks to pass**. Use **Add checks** to pick `checks`, `security` and
   `image` from the list: all three must appear as rows. With the list empty nothing is blocked.
5. Leave the bypass list empty, then **Create**.

After that each task goes through a branch and a pull request:

```powershell
git switch -c t5-5-staging
git push -u origin t5-5-staging
gh pr create --fill
gh pr merge --merge --delete-branch   # refused until the checks pass
```

## When a check fails

- API description: if the change was meant, run `uv run python scripts/openapi.py` and commit it.
- `pip-audit` or `npm audit`: a new advisory can fail a change that did not touch packages. Upgrade
  the package, or record why it does not apply before ignoring it.

Shown to work on 2026-12-31: pull request #2 added a test that always fails, and GitHub blocked
its merge. It was closed without merging.
