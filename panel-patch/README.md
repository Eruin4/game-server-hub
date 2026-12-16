# Pelican panel dual-origin patch

Lets one panel serve two addresses at once, with the console and file transfer working on both:

| Opened from | Panel links/assets | Wings address given to the browser |
|---|---|---|
| `http://192.168.0.3:8090` (LAN, `APP_URL`) | `http://192.168.0.3:8090` | `http://192.168.0.3:8080` (node setting) |
| `https://eruinserver.your-tailnet.ts.net:8445` (tailnet) | that origin | `https://eruinserver.your-tailnet.ts.net:8446` |

CLI, queue worker, scheduler, Panel → Wings API calls, server transfers and JWT audiences keep
`APP_URL` and `Node::getConnectionAddress()` unchanged.

## Pieces
- `app.patch`: new `app/Support/PanelOrigin.php`; `AppServiceProvider` uses `PanelOrigin::alternate()`
  for `useOrigin`/`useAssetOrigin`/`forceHttps`; 8 browser-facing call sites use `PanelOrigin::wingsAddress()`
  (websocket, console widget, file download ×2, upload, backup download, node connectivity check ×2).
- `caddy.patch`: site line becomes `{$CADDY_APP_URL} {$CADDY_EXTRA_SITES}`.
- `check-callsites.sh`: build fails if upstream's `getConnectionAddress()` call count changes (12 before, 5 after).
- `Dockerfile`: `FROM ${PANEL_IMAGE}` (digest in `../.env`), `git apply --check` then apply.
- Runtime env in `../compose.yml`: `PANEL_ALT_URL`, `PANEL_ALT_WINGS` (`node_fqdn=url`), `CADDY_EXTRA_SITES`
  (`http://eruinserver.your-tailnet.ts.net:8090` — tailscale serve forwards to 8090, so Caddy sees that port).
- Outside the image: `/etc/pelican/config.yml` `allowed_origins: [https://eruinserver.your-tailnet.ts.net:8445]`;
  tailscale serve `:8445 → 192.168.0.3:8090`, `:8446 → 192.168.0.3:8080`.

Log in separately on each origin (cookies are per host).

## Upgrading Pelican
1. Put the new digest in `../.env` `PANEL_IMAGE`.
2. `docker compose build panel` — fails on `git apply --check` (patch drift) or the call-site count (new caller).
   On a new caller: browser-facing → `PanelOrigin::wingsAddress()`, internal → leave; update the counts.
   Regenerate a patch: copy the upstream files out, `git init`, commit, re-apply edits, `git diff --cached`.
3. Test on a copy before swapping (what was done for 219045a2): copy volume `game-server-hub_pelican-data`
   to a scratch volume, run the image on `127.0.0.1:18090` with supervisord limited to php-fpm + caddy
   (no queue/scheduler), and compare `/login` asset origins and `/api/client/servers/<id>/websocket`
   with `Host: 192.168.0.3:8090` vs `Host: eruinserver.your-tailnet.ts.net:8090`.
4. `docker compose up -d panel`, then check both origins in a browser (login, console, file up/download).

## Rollback
`compose.yml.bak-20261207` (upstream image, no extra env) + `docker compose up -d panel`;
`wings-config.yml.bak-20261207` → `/etc/pelican/config.yml`, `docker compose restart wings`.
