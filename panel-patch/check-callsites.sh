#!/bin/sh
# Guards the patch against upstream drift: counts Node::getConnectionAddress() call sites under app/.
# before: upstream must have exactly the call sites this patch was written for (a new one may be browser-facing).
# after:  the browser-facing ones must be gone (only internal callers + the PanelOrigin fallback remain).
set -eu
count=$(grep -rn 'getConnectionAddress()' /var/www/html/app | grep -vc 'function getConnectionAddress')
case "$1" in
  before) want=12 ;;   # 219045a2: 8 browser-facing + 4 internal (NodeList, AppServiceProvider HTTP client, Transfer, JWT)
  after)  want=5 ;;    # 4 internal + PanelOrigin::wingsAddress fallback
esac
if [ "$count" -ne "$want" ]; then
  echo "getConnectionAddress() call sites ($1): found $count, expected $want." >&2
  grep -rn 'getConnectionAddress()' /var/www/html/app | grep -v 'function getConnectionAddress' >&2
  echo "Upstream changed: review each site (browser-facing -> PanelOrigin::wingsAddress) and update this script." >&2
  exit 1
fi
echo "call sites ($1): $count OK"
