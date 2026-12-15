#!/usr/bin/env sh
# Publish SessionBot to GitHub.
#
# Requires a GitHub access token with `repo` scope in GH_TOKEN (or GITHUB_TOKEN).
# The token is read from the environment only: it is never written to
# .git/config, never printed and never committed.
#
#   GH_TOKEN=ghp_xxx sh scripts/publish_github.sh            # create + push
#   GH_TOKEN=ghp_xxx sh scripts/publish_github.sh --dry-run  # show what would happen
#
# The repository is created PRIVATE. This script never changes visibility.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

REPO_NAME="${REPO_NAME:-session-bot}"
DESCRIPTION="${DESCRIPTION:-Modular asyncio plugin framework for a Session messenger bot: Python core, Node.js sidecar, local-only API, offline tests.}"
TOPICS="${TOPICS:-session-messenger,chatbot,python,asyncio,plugin-framework,nodejs,sqlite,automation,privacy,termux}"
API="${GITHUB_API:-https://api.github.com}"

DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

TOKEN="${GH_TOKEN:-${GITHUB_TOKEN:-}}"
if [ "$DRY_RUN" -eq 0 ] && [ -z "$TOKEN" ]; then
    echo "error: set GH_TOKEN (or GITHUB_TOKEN) to a GitHub token with repo scope" >&2
    exit 2
fi

say() { printf '==> %s\n' "$*"; }

# --- helpers -----------------------------------------------------------------
api() {  # api METHOD PATH [JSON_BODY]
    method="$1"; path="$2"; body="${3:-}"
    if [ -n "$body" ]; then
        curl -fsS -X "$method" -H "Authorization: Bearer $TOKEN" \
             -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2022-11-28" \
             -H "Content-Type: application/json" -d "$body" "$API$path"
    else
        curl -fsS -X "$method" -H "Authorization: Bearer $TOKEN" \
             -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2022-11-28" \
             "$API$path"
    fi
}

json_field() {  # json_field JSON FIELD  (no jq dependency)
    python3 -c 'import json,sys; print(json.loads(sys.stdin.read()).get(sys.argv[1], "") or "")' "$1"
}

if [ "$DRY_RUN" -eq 1 ]; then
    say "dry run - nothing is sent to GitHub"
    say "repository:   $REPO_NAME (private)"
    say "description:  $DESCRIPTION"
    say "topics:       $TOPICS"
    say "branches:     $(git branch --format='%(refname:short)' | tr '\n' ' ')"
    say "tags:         $(git tag | tr '\n' ' ')"
    say "commits:      $(git rev-list --count HEAD)"
    say "tracked files: $(git ls-files | wc -l)"
    exit 0
fi

# --- who am I ----------------------------------------------------------------
OWNER=$(api GET /user | json_field login)
[ -n "$OWNER" ] || { echo "error: could not read the authenticated user" >&2; exit 1; }
say "authenticated as $OWNER"

# --- create the repository if needed -----------------------------------------
if api GET "/repos/$OWNER/$REPO_NAME" >/dev/null 2>&1; then
    say "repository $OWNER/$REPO_NAME already exists - using it"
else
    say "creating private repository $OWNER/$REPO_NAME"
    api POST /user/repos "$(python3 - "$REPO_NAME" "$DESCRIPTION" <<'PY'
import json, sys
print(json.dumps({"name": sys.argv[1], "description": sys.argv[2], "private": True,
                  "has_issues": True, "has_wiki": False, "auto_init": False}))
PY
)" >/dev/null
fi

# --- description and topics ---------------------------------------------------
api PATCH "/repos/$OWNER/$REPO_NAME" "$(python3 - "$DESCRIPTION" <<'PY'
import json, sys
print(json.dumps({"description": sys.argv[1], "has_wiki": False}))
PY
)" >/dev/null || say "warning: could not update the description"

api PUT "/repos/$OWNER/$REPO_NAME/topics" "$(python3 - "$TOPICS" <<'PY'
import json, sys
print(json.dumps({"names": [t.strip() for t in sys.argv[1].split(",") if t.strip()]}))
PY
)" >/dev/null || say "warning: could not set topics (token may lack admin rights)"

# --- push ----------------------------------------------------------------------
REMOTE="https://github.com/$OWNER/$REPO_NAME.git"
if git remote get-url origin >/dev/null 2>&1; then
    git remote set-url origin "$REMOTE"
else
    git remote add origin "$REMOTE"
fi

# Authenticate per push with a header, so the token never lands in .git/config.
AUTH_HEADER=$(printf 'x-access-token:%s' "$TOKEN" | base64 | tr -d '\n')
push() {
    git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $AUTH_HEADER" \
        push --set-upstream origin "$1"
}
say "pushing main"
push main
for b in $(git branch --format='%(refname:short)' | grep -v '^main$'); do
    say "pushing $b"
    push "$b"
done
say "pushing tags"
git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $AUTH_HEADER" push origin --tags

say "done: https://github.com/$OWNER/$REPO_NAME"
say "release notes: docs/releases/v0.1.0.md (create the release in the GitHub UI or with gh)"
