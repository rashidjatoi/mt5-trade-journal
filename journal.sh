#!/bin/bash
# MT5 Trade Journal launcher.
#   journal.sh          open the journal page
#   journal.sh update   export fresh history from MT5 (read-only), then open the page
#   journal.sh auto     export fresh history only (used by the daily timer)
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; cd "$DIR" || exit 1
# defaults, override them in journal.conf (see journal.conf.example)
WINEPREFIX="$HOME/.mt5"
WINE_PYTHON='C:\Python312\python.exe'
MT5_PATH='C:\Program Files\MetaTrader 5\terminal64.exe'
ACC_DIR=""                 # Linux folder of <login>.env files; empty = only the account the terminal is logged into
SKIP_IF=""                 # regex of running processes that mean "the terminal is busy, do not switch accounts now"
[ -f "$DIR/journal.conf" ] && . "$DIR/journal.conf"
ICON="$DIR/icon.svg"
note() { command -v notify-send >/dev/null && notify-send -i "$ICON" "$@"; echo "$*"; }

export_history() {
  if pgrep -f "export_history.py" >/dev/null; then note "Trade Journal" "An update is already running."; return 1; fi
  if [ -n "$SKIP_IF" ] && pgrep -f "$SKIP_IF" >/dev/null; then
    note "Trade Journal" "Skipped update: a bot is using the MT5 terminal ($SKIP_IF)."; return 1; fi
  [ "$1" = quiet ] || note "Trade Journal" "Reading your MT5 history… this can take a few minutes."
  WIN_ACC=""; [ -n "$ACC_DIR" ] && WIN_ACC="Z:$(echo "$ACC_DIR" | sed 's#/#\\#g')"
  WINEPREFIX="$WINEPREFIX" WINEDEBUG=-all MT5_PATH="$MT5_PATH" ACC_DIR="$WIN_ACC" \
    timeout 1800 wine "$WINE_PYTHON" -I -u -W ignore export_history.py > export.log 2>&1
  if grep -q '^wrote ' export.log; then note "Trade Journal updated" "$(grep '^wrote ' export.log | sed 's/.* - //')"
  else note -u critical "Trade Journal" "Update failed - see $DIR/export.log"; return 1; fi
}

case "$1" in
  update) export_history ;;
  auto)   export_history quiet; exit $? ;;
esac
xdg-open "file://$DIR/index.html" >/dev/null 2>&1 &
