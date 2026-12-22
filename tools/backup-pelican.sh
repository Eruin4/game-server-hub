#!/usr/bin/env bash
# Back up stopped game servers and the running Panel's SQLite database.
set -euo pipefail
umask 077

if [[ $# != 1 || "$1" != /* || ! -d "$1" ]]; then
  echo "Usage: $0 /absolute/path/to/existing/private/backup-directory" >&2
  exit 2
fi

destination=$(realpath -e -- "$1")
volumes=/srv/storage/pelican/volumes
panel=pelican-panel
wings=pelican-wings

if [[ $(stat -c '%u:%a' -- "$destination") != "$(id -u):700" ||
      $(stat -c %d -- "$destination") == "$(stat -c %d -- "$volumes")" ]]; then
  echo "The backup directory must be owner-only and on a separate filesystem." >&2
  exit 2
fi

exec 9>"$destination/.backup.lock"
flock -n 9 || { echo "A Pelican backup is already running." >&2; exit 1; }

check_games_stopped() {
  local containers mounts container
  containers=$(docker ps -q) || return 1
  for container in $containers; do
    mounts=$(docker inspect --format '{{range .Mounts}}{{println .Source}}{{end}}' "$container") || return 1
    if [[ $'\n'"$mounts"$'\n' == *$'\n'"$volumes"$'\n'* ||
          $'\n'"$mounts" == *$'\n'"$volumes/"* ]]; then
      echo "A game world is mounted by a running container. Stop all game servers before backing up." >&2
      return 1
    fi
  done
}

check_games_stopped
stage=$(mktemp -d -- "$destination/.partial.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

printf 'Backing up the Panel configuration and database.\n'
docker exec "$panel" cat /pelican-data/.env > "$stage/panel.env"
docker exec "$panel" php -r '
$path = tempnam(sys_get_temp_dir(), "pelican-backup-");
if ($path === false) {
    exit(1);
}
try {
    $source = new SQLite3("/pelican-data/database.sqlite", SQLITE3_OPEN_READONLY);
    $source->busyTimeout(5000);
    $copy = new SQLite3($path);
    if (!$source->backup($copy) || $copy->querySingle("PRAGMA quick_check") !== "ok") {
        throw new RuntimeException("Could not create a consistent Panel database backup.");
    }
    $copy->close();
    if (readfile($path) === false) {
        throw new RuntimeException("Could not read the Panel database backup.");
    }
} finally {
    unlink($path);
}' > "$stage/database.sqlite"

test -s "$stage/panel.env"
test -s "$stage/database.sqlite"
docker exec "$panel" tar -C /pelican-data -cf - storage plugins | gzip -1 > "$stage/panel-files.tar.gz"
tar -tzf "$stage/panel-files.tar.gz" > /dev/null
cp -- /etc/pelican/config.yml "$stage/wings-config.yml"
docker inspect --format '{{.Name}} {{.Image}}' "$panel" "$wings" > "$stage/images.txt"

printf 'Archiving stopped game data.\n'
docker cp -a "$wings:$volumes/." - | gzip -1 > "$stage/worlds.tar.gz"
check_games_stopped
tar -tzf "$stage/worlds.tar.gz" > /dev/null
(
  cd -- "$stage"
  sha256sum -- panel.env database.sqlite panel-files.tar.gz wings-config.yml images.txt worlds.tar.gz > SHA256SUMS
)

snapshot="$destination/pelican-$(date -u +%Y%m%dT%H%M%SZ)-${stage##*.}"
mv -T -- "$stage" "$snapshot"
trap - EXIT
printf 'Verified backup published at %s\n' "$snapshot"
