#!/usr/bin/env bash
set -Eeuo pipefail

candidate_dir="${DAVEAI_CANDIDATE_DIR:-/tmp/daveai-game-runtime-20260725}"
candidate_html="$candidate_dir/daveai-ui-v6.html"
candidate_css="$candidate_dir/assets/daveai-v6.css"
candidate_catalog="$candidate_dir/daveai-project-catalog.json"
candidate_game="$candidate_dir/games/asteroids"
release="20260725-game-runtime-1"

expected_html="5f16e88fce3d577571fe885a1842a402f74a1e95103102ec3b76138553361bbc"
expected_css="42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164"
expected_catalog="1e77e1b555d3208bee78262202c5e21f3a03cf36d241bfdd827afd375cb6df8d"
expected_game_html="51400b7a05d2af8fb2cef5f5bbd6a1916a46e1320083ffa9dccd5cb30ebadb3c"
expected_game_css="3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a"
expected_game_js="bd67ba56667338db78b8fa95f1442574f7287ec4902645a823768456a1d3602d"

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
grep -q "/assets/daveai-v6.css?v=$release" "$candidate_html"
grep -Fq 'onclick="launchCarouselGame(${i})"' "$candidate_html"
grep -q '"statusDefinitions"' "$candidate_catalog"
grep -q '"launchMode": "external"' "$candidate_catalog"
grep -q "data-release=\"$release\"" "$candidate_game/index.html"
grep -q '__daveaiGameDiagnostics' "$candidate_game/game.js"
if grep -Eqi 'fromSubscription|azureKey|speechSynthesisVoiceName' "$candidate_game/game.js"; then
  echo "refusing deployment: Asteroids source contains a cloud speech credential path" >&2
  exit 1
fi
node --check "$candidate_game/game.js"

web_root="/var/www/agentic-website"
game_root="$web_root/games"
live_game="$game_root/asteroids"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-game-runtime"
stage_game="$game_root/.asteroids-${stamp}"
mkdir -p "$backup"
cp -a "$web_root/index.html" "$backup/index.html"
cp -a "$web_root/daveai-ui-v6.html" "$backup/daveai-ui-v6.html"
cp -a "$web_root/assets/daveai-v6.css" "$backup/daveai-v6.css"
cp -a "$web_root/daveai-project-catalog.json" "$backup/daveai-project-catalog.json"

files_installed=0
game_swapped=0
rollback() {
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

require_hash "$expected_html" "$web_root/index.html"
require_hash "$expected_html" "$web_root/daveai-ui-v6.html"
require_hash "$expected_css" "$web_root/assets/daveai-v6.css"
require_hash "$expected_catalog" "$web_root/daveai-project-catalog.json"
require_hash "$expected_game_html" "$live_game/index.html"
require_hash "$expected_game_css" "$live_game/styles.css"
require_hash "$expected_game_js" "$live_game/game.js"
node --check "$live_game/game.js"

public_html="$(curl --fail --silent "https://daveai.tech/?release=$stamp")"
public_game="$(curl --fail --silent "https://daveai.tech/games/asteroids/index.html?release=$stamp")"
grep -q "/assets/daveai-v6.css?v=$release" <<<"$public_html"
grep -Fq 'onclick="launchCarouselGame(${i})"' <<<"$public_html"
grep -q "data-release=\"$release\"" <<<"$public_game"
test "$(curl --fail --silent "https://daveai.tech/assets/daveai-v6.css?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_css"
test "$(curl --fail --silent "https://daveai.tech/daveai-project-catalog.json?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_catalog"
test "$(curl --fail --silent "https://daveai.tech/games/asteroids/styles.css?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_game_css"
test "$(curl --fail --silent "https://daveai.tech/games/asteroids/game.js?release=$stamp" | sha256sum | awk '{print $1}')" = "$expected_game_js"
curl --fail --silent "https://daveai.tech/games/asteroids/game.js?release=$stamp" | node --check -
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
printf 'homepage=ok catalog=ok asteroids=ok brain=ok\n'
