#!/usr/bin/env bash
# Put the credit card purchases from the bank's SMS into the app, every 5 minutes, from Messages on this Mac.
#   ./card-messages.sh install     build the reader and start it; then turn on Full Disk Access for it
#   ./card-messages.sh check       read now and show the result
#   ./card-messages.sh uninstall   stop it and move it to the Trash; the expenses stay
set -euo pipefail
cd "$(dirname "$0")"

LABEL=local.expense.card-messages
HOME_DIR="$HOME/.local/share/expense"
APP="$HOME_DIR/Expense Card Messages.app"
BIN="$APP/Contents/MacOS/read-card-messages"
RESULT="$HOME_DIR/card-messages.txt"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"

check() {
  launchctl kickstart -k "gui/$UID/$LABEL"
  sleep 5
  cat "$RESULT"
}

case "${1:-}" in
  install)
    # Built again only when its source changed: a new build needs Full Disk Access again.
    if [ ! "$BIN" -nt backend/read_card_messages.swift ]; then
      mkdir -p "$APP/Contents/MacOS"
      swiftc -O backend/read_card_messages.swift -o "$BIN"
      cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>$LABEL</string>
  <key>CFBundleName</key><string>Expense Card Messages</string>
  <key>CFBundleExecutable</key><string>read-card-messages</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
      codesign --force --sign - "$APP"
    fi
    mkdir -p "$(dirname "$AGENT")"
    cat > "$AGENT" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$BIN</string><string>$RESULT</string></array>
  <key>StartInterval</key><integer>300</integer>
  <key>RunAtLoad</key><true/>
</dict></plist>
PLIST
    launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$UID" "$AGENT"
    open -R "$APP"
    open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
    echo "Now turn on Expense Card Messages under Full Disk Access. If it is not in the list, drag it there from the Finder window."
    echo "Then run: ./card-messages.sh check"
    ;;
  check) check ;;
  uninstall)
    launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
    for made in "$AGENT" "$APP" "$RESULT"; do [ ! -e "$made" ] || trash "$made"; done
    echo "Stopped. You can also remove it from the list under Full Disk Access."
    ;;
  *) sed -n '2,5p' "$0"; exit 1 ;;
esac
