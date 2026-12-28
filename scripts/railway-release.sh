#!/usr/bin/env bash
# Export only tracked service files, never the checkout's environment or data.
set -euo pipefail
sha=$(git rev-parse HEAD)
if (( $# > 1 )) || [[ $# == 1 && $1 != --check ]]; then
  echo "Usage: bash scripts/railway-release.sh [--check]" >&2
  exit 2
fi
if [[ ${1:-} != --check ]]; then
  : "${RAILWAY_TOKEN:?Missing production project token}"
  : "${RAILWAY_PROJECT_ID:?Missing Railway project ID}"
  : "${PINGAI_PUBLIC_ORIGIN:?Missing production HTTPS origin}"
  [[ $PINGAI_PUBLIC_ORIGIN =~ ^https://[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || exit 1
  [[ $sha == "${GITHUB_SHA:?}" && $GITHUB_REF == refs/heads/main && $GITHUB_EVENT_NAME == push ]] || exit 1
fi
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
for service in api worker web; do
  dir="$stage/$service"
  mkdir "$dir"
  if [[ $service == web ]]; then
    git archive "$sha" frontend | tar -xf - -C "$dir" --strip-components=1
    rm -f "$dir/.env.example"
    test -f "$dir/package-lock.json"
  else
    git archive "$sha" backend/app backend/migrations backend/pyproject.toml backend/uv.lock \
      backend/.python-version backend/install_embeddings.py backend/railway.toml \
      backend/railway.worker.toml | tar -xf - -C "$dir" --strip-components=1
    if [[ $service == worker ]]; then
      mv "$dir/railway.worker.toml" "$dir/railway.toml"
    else
      rm "$dir/railway.worker.toml"
    fi
    test -f "$dir/install_embeddings.py"
  fi
  test -f "$dir/railway.toml"
  test -z "$(find "$dir" \( -name '.env*' -o -name .local -o -name .git -o -type l \) -print)"
  echo "$sha" > "$dir/REVISION"
  echo "PingAI $sha $service"
  if [[ ${1:-} == --check ]]; then continue; fi
  # Without --detach, Railway CLI waits for SUCCESS and fails on a bad deploy.
  (cd "$dir" && railway up --no-gitignore --project "$RAILWAY_PROJECT_ID" -e production \
    -s "$service" -m "PingAI $sha $service" >"$stage/$service.log" 2>&1) || {
      echo "::error::Check the private Railway $service build and deployment logs."
      exit 1
    }
done
if [[ ${1:-} == --check ]]; then exit 0; fi
curl -fsS --retry 4 --max-time 15 "$PINGAI_PUBLIC_ORIGIN/health" >/dev/null
