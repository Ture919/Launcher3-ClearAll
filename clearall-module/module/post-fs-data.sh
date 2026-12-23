#!/system/bin/sh
# clear all+home fix (Ture919) - runs before the module files are mounted, so /system_ext still shows
# the LineageOS launcher. If it is no longer the one the module was built from (LineageOS update), the module
# is not mounted (skip_mount): the original launcher stays and service.sh posts a notification.
MODDIR=${0%/*}
ROM=/system_ext/priv-app/Launcher3QuickStep/Launcher3QuickStep.apk
EXPECTED=$(cat "$MODDIR/rom_sha256" 2>/dev/null)
NOW=$(sha256sum "$ROM" 2>/dev/null | cut -d' ' -f1)
if [ -n "$EXPECTED" ] && [ "$NOW" = "$EXPECTED" ]; then
  rm -f "$MODDIR/skip_mount" "$MODDIR/rom_changed"
else
  touch "$MODDIR/skip_mount"
  echo "$(date) rom=$NOW expected=$EXPECTED" > "$MODDIR/rom_changed"
fi
