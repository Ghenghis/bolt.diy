#!/usr/bin/env bash
set -Eeuo pipefail

candidate_dir="${DAVEAI_CANDIDATE_DIR:-/tmp/daveai-game-runtime-20260725}"
candidate_html="$candidate_dir/daveai-ui-v6.html"
candidate_css="$candidate_dir/assets/daveai-v6.css"
candidate_catalog="$candidate_dir/daveai-project-catalog.json"
candidate_game="$candidate_dir/games/asteroids"
candidate_checkers="$candidate_dir/games/checkers-crowning"
release="20260725-game-runtime-3"

expected_html="a6d8854c11b9ed8cf61b492cfecd51e1cc9f41a90bce7289d64061cc8705be7b"
expected_css="42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164"
expected_catalog="fa32d173d5739fc00fe927edfd2fbdaa55d863b66dd67e64c56a48f2a7038f60"
expected_game_html="16442f0ef4e6ed3e8e8bb1ec3b3ca70818aa60c498d08137d8b2a04af31f4856"
expected_game_css="3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a"
expected_game_js="bf456aa8fb4d16cf754244659033e7af26e280fd6d9015e5c43e8a6e1163a0c2"
expected_checkers_html="c5d512742c8ea1bd41bb37bce7725d338698140f9fa75f682f4aab203bf21d66"
expected_checkers_css="8014c98856c671ccdf3231683bc78a9a41b8f78797569e633439987b209b7685"
expected_checkers_js="14f2382d32edcaecf00cd4cdfe8faa453641361843824fd354d5c9d3e4b9abac"

require_hash() {
  local expected="$1"
  local file="$2"
  test "$(sha256sum "$file" | awk '{print $1}')" = "$expected"
}

require_hash "$expected_html" "$candidate_html"
require_hash "$expected_css" "$candidate_css"
require_hash "$expected_catalog" "$candidate_catalog"
require_hash "$expected_game_html" "$candidate_game/index.html"
require_hash "$expected_game_css" "$candidate_game/styles.css"
require_hash "$expected_game_js" "$candidate_game/game.js"
require_hash "$expected_checkers_html" "$candidate_checkers/index.html"
require_hash "$expected_checkers_css" "$candidate_checkers/styles.css"
require_hash "$expected_checkers_js" "$candidate_checkers/game.js"
grep -q "/assets/daveai-v6.css?v=$release" "$candidate_html"
grep -Fq 'data-game-action="launch" data-index="${i}"' "$candidate_html"
grep -q 'voice greeting unavailable' "$candidate_html"
grep -q '"statusDefinitions"' "$candidate_catalog"
grep -q '"launchMode": "external"' "$candidate_catalog"
grep -q '"srv-game-checkers-crowning"' "$candidate_catalog"
grep -q '"url": "https://daveai.tech/games/checkers-crowning/index.html"' "$candidate_catalog"
grep -q "data-release=\"$release\"" "$candidate_game/index.html"
grep -q '__daveaiGameDiagnostics' "$candidate_game/game.js"
grep -q "data-release=\"$release\"" "$candidate_checkers/index.html"
grep -q '__checkersCrowningDiagnostics' "$candidate_checkers/game.js"
grep -q 'seedCrownProof' "$candidate_checkers/game.js"
if grep -Eqi 'fromSubscription|azureKey|speechSynthesisVoiceName' "$candidate_game/game.js"; then
  echo "refusing deployment: Asteroids source contains a cloud speech credential path" >&2
  exit 1
fi
if grep -Eqi 'fromSubscription|azureKey|speechSynthesisVoiceName' "$candidate_checkers/game.js"; then
  echo "refusing deployment: Checkers Crowning source contains a cloud speech credential path" >&2
  exit 1
fi
node --check "$candidate_game/game.js"
node --check "$candidate_checkers/game.js"

web_root="/var/www/agentic-website"
game_root="$web_root/games"
live_game="$game_root/asteroids"
live_checkers="$game_root/checkers-crowning"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-game-runtime"
stage_game="$game_root/.asteroids-${stamp}"
stage_checkers="$game_root/.checkers-crowning-${stamp}"
mkdir -p "$backup"
cp -a "$web_root/index.html" "$backup/index.html"
cp -a "$web_root/daveai-ui-v6.html" "$backup/daveai-ui-v6.html"
cp -a "$web_root/assets/daveai-v6.css" "$backup/daveai-v6.css"
cp -a "$web_root/daveai-project-catalog.json" "$backup/daveai-project-catalog.json"

files_installed=0
game_swapped=0
checkers_swapped=0
checkers_had_live=0
rollback() {
  if [ "$checkers_swapped" -eq 1 ]; then
    if [ -d "$live_checkers" ]; then
      mv "$live_checkers" "$backup/checkers-crowning-failed"
    fi
    if [ "$checkers_had_live" -eq 1 ]; then
      mv "$backup/checkers-crowning-live" "$live_checkers"
    fi
  elif [ -d "$stage_checkers" ]; then
    mv "$stage_checkers" "$backup/checkers-crowning-stage-failed"
  fi
  if [ "$game_swapped" -eq 1 ]; then
    if [ -d "$live_game" ]; then
      mv "$live_game" "$backup/asteroids-failed"
    fi
    mv "$backup/asteroids-live" "$live_game"
  elif [ -d "$stage_game" ]; then
    mv "$stage_game" "$backup/asteroids-stage-failed"
  fi
  if [ "$files_installed" -eq 1 ]; then
    install -o www-data -g www-data -m 0644 "$backup/index.html" "$web_root/index.html"
    install -o root -g root -m 0644 "$backup/daveai-ui-v6.html" "$web_root/daveai-ui-v6.html"
    install -o www-data -g www-data -m 0644 "$backup/daveai-v6.css" "$web_root/assets/daveai-v6.css"
    install -o www-data -g www-data -m 0644 "$backup/daveai-project-catalog.json" "$web_root/daveai-project-catalog.json"
  fi
}
trap rollback ERR

files_installed=1
install -o root -g root -m 0644 "$candidate_html" "$web_root/daveai-ui-v6.html"
install -o www-data -g www-data -m 0644 "$candidate_html" "$web_root/index.html"
install -o www-data -g www-data -m 0644 "$candidate_css" "$web_root/assets/daveai-v6.css"
install -o www-data -g www-data -m 0644 "$candidate_catalog" "$web_root/daveai-project-catalog.json"

install -d -o www-data -g www-data -m 0755 "$stage_game"
install -o www-data -g www-data -m 0644 "$candidate_game/index.html" "$stage_game/index.html"
install -o www-data -g www-data -m 0644 "$candidate_game/styles.css" "$stage_game/styles.css"
install -o www-data -g www-data -m 0644 "$candidate_game/game.js" "$stage_game/game.js"
mv "$live_game" "$backup/asteroids-live"
mv "$stage_game" "$live_game"
game_swapped=1

install -d -o www-data -g www-data -m 0755 "$stage_checkers"
install -o www-data -g www-data -m 0644 "$candidate_checkers/index.html" "$stage_checkers/index.html"
install -o www-data -g www-data -m 0644 "$candidate_checkers/styles.css" "$stage_checkers/styles.css"
install -o www-data -g www-data -m 0644 "$candidate_checkers/game.js" "$stage_checkers/game.js"
if [ -d "$live_checkers" ]; then
  mv "$live_checkers" "$backup/checkers-crowning-live"
  checkers_had_live=1
fi
mv "$stage_checkers" "$live_checkers"
checkers_swapped=1

require_hash "$expected_html" "$web_root/index.html"
require_hash "$expected_html" "$web_root/daveai-ui-v6.html"
require_hash "$expected_css" "$web_root/assets/daveai-v6.css"
require_hash "$expected_catalog" "$web_root/daveai-project-catalog.json"
require_hash "$expected_game_html" "$live_game/index.html"
require_hash "$expected_game_css" "$live_game/styles.css"
require_hash "$expected_game_js" "$live_game/game.js"
require_hash "$expected_checkers_html" "$live_checkers/index.html"
require_hash "$expected_checkers_css" "$live_checkers/styles.css"
require_hash "$expected_checkers_js" "$live_checkers/game.js"
node --check "$live_game/game.js"
node --check "$live_checkers/game.js"

public_html="$(curl --fail --silent "https://daveai.tech/?release=$stamp")"
public_game="$(curl --fail --silent "https://daveai.tech/games/asteroids/index.html?release=$stamp")"
public_checkers="$(curl --fail --silent "https://daveai.tech/games/checkers-crowning/index.html?release=$stamp")"
grep -q "/assets/daveai-v6.css?v=$release" <<<"$public_html"
grep -Fq 'data-game-action="launch" data-index="${i}"' <<<"$public_html"
grep -q 'voice greeting unavailable' <<<"$public_html"
grep -q "data-release=\"$release\"" <<<"$public_game"
grep -q "data-release=\"$release\"" <<<"$public_checkers"
test "$(curl --fail --silent "https://daveai.tech/assets/daveai-v6.css?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_css"
test "$(curl --fail --silent "https://daveai.tech/daveai-project-catalog.json?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_catalog"
test "$(curl --fail --silent "https://daveai.tech/games/asteroids/styles.css?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_game_css"
test "$(curl --fail --silent "https://daveai.tech/games/asteroids/game.js?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_game_js"
test "$(curl --fail --silent "https://daveai.tech/games/checkers-crowning/styles.css?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_checkers_css"
test "$(curl --fail --silent "https://daveai.tech/games/checkers-crowning/game.js?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_checkers_js"
curl --fail --silent "https://daveai.tech/games/asteroids/game.js?release=$stamp" | node --check -
curl --fail --silent "https://daveai.tech/games/checkers-crowning/game.js?release=$stamp" | node --check -
curl --fail --silent https://api.daveai.tech/health | grep -q '"tools":120'

trap - ERR
printf 'backup=%s\n' "$backup"
printf 'release=%s\n' "$release"
printf 'html_sha256=%s\n' "$expected_html"
printf 'css_sha256=%s\n' "$expected_css"
printf 'catalog_sha256=%s\n' "$expected_catalog"
printf 'asteroids_html_sha256=%s\n' "$expected_game_html"
printf 'asteroids_css_sha256=%s\n' "$expected_game_css"
printf 'asteroids_js_sha256=%s\n' "$expected_game_js"
printf 'checkers_html_sha256=%s\n' "$expected_checkers_html"
printf 'checkers_css_sha256=%s\n' "$expected_checkers_css"
printf 'checkers_js_sha256=%s\n' "$expected_checkers_js"
printf 'homepage=ok catalog=ok asteroids=ok checkers=ok brain=ok\n'
