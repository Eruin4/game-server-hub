#!/usr/bin/env bash
# Keep four successful snapshots in the dedicated scheduled-backup directory.
set -euo pipefail
umask 077
export LC_ALL=C

if [[ $# != 1 || "$1" != /* || ! -d "$1" || -L "$1" ]]; then
    echo "Specify an existing absolute scheduled-backup directory." >&2
    exit 2
fi
directory=$(realpath -e -- "$1")
if [[ ${directory##*/} != weekly || $(stat -c '%u:%a' -- "$directory") != "$(id -u):700" ]]; then
    echo "The scheduled-backup directory must be a private directory named weekly." >&2
    exit 2
fi

exec 9>"$directory/.scheduled.lock"
flock -n 9 || { echo "A scheduled backup is already running." >&2; exit 1; }
bash "$(dirname -- "${BASH_SOURCE[0]}")/backup-pelican.sh" "$directory"

shopt -s nullglob
archives=()
for archive in "$directory"/pelican-*; do
    if [[ -d "$archive" && ! -L "$archive" && -s "$archive/SHA256SUMS" &&
          ! -L "$archive/SHA256SUMS" &&
          ${archive##*/} =~ ^pelican-[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9]{8}$ ]]; then
        archives+=("$archive")
    fi
done

for (( index=0; index < ${#archives[@]} - 4; index++ )); do
    archive=${archives[index]}
    rm -rf --one-file-system --preserve-root=all -- "$archive"
    printf 'Expired scheduled snapshot: %s\n' "${archive##*/}"
done
