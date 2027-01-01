#!/usr/bin/env bash
# Redraw the map of this app from the code as it is now: ./.archify/update.sh && open .archify/map/index.html
# Needs the archify skill and node. If a page fails, the old map stays as it was.
set -euo pipefail
cd "$(dirname "$0")/.."
export ARCHIFY_UPDATE_CHECK_DISABLED=1
archify="${ARCHIFY:-$HOME/.claude/skills/archify/bin/archify.mjs}"
work=$(mktemp -d); mkdir "$work/json" "$work/map" "$work/map/source"

python3 .archify/build.py . "$work/json" HEAD
# archify checks each cited line against a commit. This one holds only the cited files and moves no branch.
cited=$(python3 - "$work/json" <<'PY'
import json, pathlib, sys
def walk(x):
    if isinstance(x, dict):
        if "path" in x and "line" in x: yield x["path"]
        for v in x.values(): yield from walk(v)
    elif isinstance(x, list):
        for v in x: yield from walk(v)
print("\n".join(sorted({p for f in pathlib.Path(sys.argv[1]).glob("*.json") for p in walk(json.loads(f.read_text()))})))
PY
)
export GIT_INDEX_FILE="$work/index"
git read-tree HEAD
while IFS= read -r file; do git add -- "$file"; done <<<"$cited"
revision=$(git commit-tree "$(git write-tree)" -p HEAD -m "map snapshot")
unset GIT_INDEX_FILE
python3 .archify/build.py . "$work/json" "$revision"

failed=0
for spec in "$work"/json/*.json; do
  name=$(basename "$spec" .json); type=${name##*.}; name=${name%.*}
  if node "$archify" finalize "$type" "$spec" "$work/map/$name.html" --repo-root "$PWD" --quality showcase --json \
      --out-dir "$work/evidence/$name" >"$work/$name.log" 2>&1; then echo "ok      $name"
  else failed=1; echo "FAILED  $name: $work/$name.log"; fi
done
[ "$failed" = 0 ] || { echo "Nothing was replaced." >&2; exit 1; }
cp "$work"/json/*.json "$work/map/source/"
mkdir -p .archify/map/source
cp "$work"/map/*.html .archify/map/; cp "$work"/map/source/*.json .archify/map/source/
echo "Map updated: $PWD/.archify/map/index.html"
