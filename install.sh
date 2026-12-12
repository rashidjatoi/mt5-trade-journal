#!/bin/bash
# Installs the Trade Journal for the current user: app-menu + desktop shortcuts and a daily auto-update timer.
#   ./install.sh            install (daily update at 07:00)
#   ./install.sh 21:30      install with another update time
#   ./install.sh --remove   uninstall shortcuts and timer (keeps your data)
set -e
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
APPS="$HOME/.local/share/applications"; UNITS="$HOME/.config/systemd/user"
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

if [ "$1" = "--remove" ]; then
  systemctl --user disable --now trade-journal.timer 2>/dev/null || true
  rm -f "$UNITS/trade-journal.service" "$UNITS/trade-journal.timer" "$APPS"/trade-journal*.desktop "$DESK"/trade-journal*.desktop
  systemctl --user daemon-reload; echo "Removed. Your files in $DIR are untouched."; exit 0
fi
WHEN="${1:-07:00}"
chmod +x "$DIR/journal.sh"; mkdir -p "$APPS" "$UNITS"

entry() {  # file name args comment
  cat > "$APPS/$1.desktop" <<E
[Desktop Entry]
Name=$2
Comment=$4
Exec="$DIR/journal.sh" $3
Icon=$DIR/icon.svg
Terminal=false
Type=Application
Categories=Office;Finance;
E
  chmod +x "$APPS/$1.desktop"
  if [ -d "$DESK" ]; then cp "$APPS/$1.desktop" "$DESK/"; chmod +x "$DESK/$1.desktop"
    gio set "$DESK/$1.desktop" metadata::trusted true 2>/dev/null || true; fi
}
entry trade-journal "Trade Journal" "" "MT5 trade history: wins, losses and why"
entry trade-journal-update "Trade Journal – Update history" "update" "Pull fresh history from MetaTrader 5, then open the journal"
update-desktop-database "$APPS" 2>/dev/null || true

cat > "$UNITS/trade-journal.service" <<E
[Unit]
Description=Trade Journal: export MT5 history

[Service]
Type=oneshot
ExecStart="$DIR/journal.sh" auto
E
cat > "$UNITS/trade-journal.timer" <<E
[Unit]
Description=Trade Journal: daily MT5 history update

[Timer]
OnCalendar=*-*-* $WHEN:00
Persistent=true
RandomizedDelaySec=120

[Install]
WantedBy=timers.target
E
systemctl --user daemon-reload
systemctl --user enable --now trade-journal.timer
echo "Installed. Shortcuts: 'Trade Journal' and 'Trade Journal – Update history'."
echo "Daily update: $WHEN (runs at next login if the computer was off). Next run:"
systemctl --user list-timers trade-journal.timer --no-pager | sed -n 2p
