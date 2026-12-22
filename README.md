# Game Server Hub

A local setup for managing dedicated servers such as Minecraft, Palworld, and Factorio
from a single screen with Pelican Panel.

- Admin page: <http://192.168.0.3:8090>
- Panel port: `8090`
- Wings API port: `8080`
- Wings SFTP port: `2022`
- Minecraft default port: `25565`
- Admin user: `eruin`
- Admin password storage: the Panel database manages the login credentials. For the owner's stored copy, see the migration steps below.

## One-time steps on the host

This setup is for an existing installation. `.env` must be prepared before it can start.
The actual password migration must be done by the owner directly on the host.

```bash
cd /home/eruin/project/game-server-hub
umask 077
if [ ! -e .env ]; then cp .env.example .env; fi
chmod 600 .env
```

1. Using an editor, move the actual value from `admin-password.txt` into `ADMIN_PASSWORD` in `.env`
   by hand. Do not paste the value on the command line, in logs, or in issues. Wrapping it in single
   quotes preserves `$`, `#`, and spaces; write a single quote inside the value as `\'`.
   `.env` is not a shell script, so do not `source` it.
2. `.env` is excluded from Git and is not mounted into containers or passed as `env_file`.
   `ADMIN_PASSWORD` is only the owner's stored copy. The actual login credentials
   live in the Panel database, so changing this value neither creates an account nor
   resets the password. After logging in, change the password in Panel and
   update the stored copy too. If you moved it to a password manager, the stored copy can be left empty.
3. After confirming the login and the new storage location, delete the old `admin-password.txt`.
   If Git is already tracking it, also stop tracking it with `git rm --cached --ignore-unmatch -- admin-password.txt`.
   `.gitignore` does not remove existing tracking or history.
   If it was exposed in history or in a shared copy, the actual password must be replaced.
4. Uncomment `PANEL_IMAGE` and `WINGS_IMAGE` in `.env` and enter the
   `ghcr.io/pelican/...@sha256:...` references of the images you reviewed. Before picking a new version
   on your own, you can check the digest of the images the existing containers used with the commands below.
   This works even if the containers are stopped. If the result is empty or
   the containers don't exist, check the digest of a compatible release separately.

   ```bash
   docker image inspect "$(docker inspect --format '{{.Image}}' pelican-panel)" --format '{{json .RepoDigests}}'
   docker image inspect "$(docker inspect --format '{{.Image}}' pelican-wings)" --format '{{json .RepoDigests}}'
   ```

   This change requires explicit image references instead of the previous `latest`. Compose
   does not enforce the digest format itself, so choose a digest rather than a tag.
5. Set `BIND_IP` and `APP_URL` together to match the actual host. The example keeps the existing
   LAN address. Avoid `0.0.0.0`, which exposes it on all interfaces.
   The Panel URL and node address in the Wings config must also match. If you switch to a
   loopback address, the access paths from remote browsers and from the Wings container must be configured separately.

`.env` is not encrypted storage but a plaintext file with permissions `600`. Apply the same
access restrictions to backups. `docker compose config --environment` can print this file's
values, so do not share its output. Docker secrets were not wired in because there is no
confirmed interface through which Panel reads the admin password from a file.

## Managing the panel

```bash
cd /home/eruin/project/game-server-hub
docker compose config --quiet
docker compose up -d
docker compose ps
docker compose logs -f panel

# 중지 / 재시작
docker compose stop
docker compose start

# 컨테이너와 네트워크 제거 (이름 있는 볼륨은 유지)
docker compose down
```

Do not use `docker compose down -v`, because it also deletes the Panel data volume.
Before updating, back up the Panel data/log volumes, `/etc/pelican`, and game data,
and confirm how to restore them. Review/change the two digests in `.env` to a compatible
version, then run `docker compose pull` and `docker compose up -d`.
If the digests are the same, `pull` alone does not change the version. Because of DB migrations,
rolling back only the images to an older version does not guarantee a safe recovery.

## Access and network

Only Panel HTTP (`8090`), Wings API (`8080`), and SFTP (`2022`) are exposed on the specified LAN
address. Game ports (e.g. `25565`) are managed not by this Compose file but by Wings' server
allocations/game container settings. HTTP has no TLS, so use it only on a trusted
LAN, and before allowing external access, configure HTTPS for Panel/Wings and a host firewall
policy that also applies to Docker ports.

Wings accesses the Docker socket to manage game containers, so it effectively has
host-administrator-level privileges. Mounting the socket `:ro` does not stop write requests
to the Docker API. This setup does not use `privileged` or host networking.
The container log path and CA certificates are read-only. The remaining Wings
paths are kept for compatibility with the existing config/storage paths, and their permissions must be checked on the host.

Game server data is managed by Pelican Wings under `/srv/storage/pelican/volumes`.
Panel and Wings both start automatically after a reboot through Docker Compose's `restart: unless-stopped`
policy.

Server backups and archives created in the GUI are kept permanently in the following locations, respectively.

```text
/srv/storage/pelican/backups
/srv/storage/pelican/archives
```

The pre-migration backup of the old Paper server is at the following location.

```text
/srv/storage/minecraft/migrations/paper-pre-pelican-2026-09-03.tar.gz
```

While all game servers are stopped, the current Pelican setup can be saved to a separate disk.
Leave Panel and Wings running, and hold off on starting game servers and changing Panel settings
until the backup finishes. The target is an owner-only directory on a filesystem separate from the game data.

```bash
install -d -m 700 /srv/backup/eruin-archives/pelican-backups
bash tools/backup-pelican.sh /srv/backup/eruin-archives/pelican-backups
```

A snapshot contains the game data, a consistent SQLite copy of Panel along with its environment settings, attached assets, and plugins,
the Wings config, image IDs, and `SHA256SUMS`. Snapshots also contain credentials, so
restrict access to the directory. Before deploying, check the files with `sha256sum -c SHA256SUMS`
in a separate recovery environment and confirm that the game servers can read their worlds.

The 2026-11-18 backup was restored into a network-isolated container. Panel responded on `/up` and
read the 3 SQLite servers correctly. Both Minecraft servers loaded their worlds and saved on shutdown,
and Palworld opened its game port with the existing saved world selected.

`pelican-weekly-backup.timer` backs up to a separate `weekly` directory on Sundays at 06:30.
When a new backup succeeds, the most recent 4 in this directory are kept.
If a game server is running or the backup disk is not mounted, that run is skipped.
The snapshots made manually above are kept separately.

## Local configuration checks

Requires Python 3 and Docker Compose v2. They do not use the daemon, real accounts, or network
connections, and the tests read only fake values from temporary files.

```bash
python3 -m unittest discover -s tests -v
# 독립 실행형 Compose 바이너리를 사용하는 경우:
COMPOSE_BIN=/path/to/docker-compose python3 -m unittest discover -s tests -v
```

## Code antislop check

Uses only the Python 3 standard library. Run it from the project root.

```bash
python3 tools/antislop.py .
python3 tools/antislop.py . --json
python3 -m unittest discover -s tests -v
```

Patterns, severities, and excluded paths can be adjusted in `tools/antislop_rules.json`.
It checks YAML/Compose, shell, and Python, and by default excludes Markdown documents, test fixtures, generated code, and
third-party code. For intentional patterns, write `antislop: ignore -- 이유` on the same line or in the comment
immediately before it. Suspected secrets are reported by type only, not by value.
Exit codes are `0` for no errors (including when there are only warnings), `1` when errors are found, and
`2` for a check/configuration failure.
