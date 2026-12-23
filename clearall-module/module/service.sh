#!/system/bin/sh
# clear all+home fix (Ture919) - notification if the module turned itself off, one-time compilation.
MODDIR=${0%/*}
until [ "$(getprop sys.boot_completed)" = 1 ]; do sleep 2; done

if [ -f "$MODDIR/rom_changed" ]; then
  case "$(getprop persist.sys.locale)" in
    it*) TITLE="clear all+home fix"
         TEXT="Il launcher di LineageOS è cambiato: il modulo si è spento da solo e c'è il launcher originale. Rifai il modulo con patch_launcher.py sul launcher nuovo." ;;
    *)   TITLE="clear all+home fix"
         TEXT="The LineageOS launcher changed: the module turned itself off and the original launcher is back. Rebuild the module with patch_launcher.py from the new launcher." ;;
  esac
  cmd notification post -S bigtext -t "$TITLE" clearall_recents "$TEXT" >/dev/null 2>&1
  exit 0
fi

# The patched launcher has no precompiled code from the ROM (the one in oat/ belongs to the original and
# Android drops it): compile it once per module version, one minute after boot.
KEY="$(cat "$MODDIR/rom_sha256" 2>/dev/null) $(grep '^versionCode=' "$MODDIR/module.prop")"
[ "$(cat "$MODDIR/.compiled" 2>/dev/null)" = "$KEY" ] && exit 0
sleep 60
echo "$KEY" > "$MODDIR/.compiled"
cmd package compile -m speed-profile -f com.android.launcher3 >/dev/null 2>&1
