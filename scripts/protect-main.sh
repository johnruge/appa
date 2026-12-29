#!/bin/sh
# Protect main once the repository is public (GitHub allows it on free accounts only for public repos):
# changes reach main only through a pull request whose CI checks (python, web, secrets) pass, with the
# branch up to date; no force-pushes, no deleting main. You, as admin, may still merge your own pull
# requests without a reviewer. Needs the gh CLI logged in as the repository's owner.
#
#   scripts/protect-main.sh johnruge/appa
set -eu
REPO="${1:?usage: scripts/protect-main.sh OWNER/REPO}"
gh api -X POST "repos/$REPO/rulesets" --input - <<'JSON'
{
  "name": "Protect main",
  "target": "branch",
  "enforcement": "active",
  "conditions": { "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] } },
  "rules": [
    { "type": "deletion" },
    { "type": "non_fast_forward" },
    { "type": "pull_request", "parameters": {
        "required_approving_review_count": 0,
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": false,
        "require_last_push_approval": false,
        "required_review_thread_resolution": true
    } },
    { "type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": true,
        "required_status_checks": [ { "context": "python" }, { "context": "web" }, { "context": "secrets" } ]
    } }
  ]
}
JSON
echo "main is protected: pull requests only, CI must pass."
