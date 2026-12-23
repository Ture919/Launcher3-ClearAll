# clear all+home fix — LineageOS launcher

Adds a **Clear all** button next to **Screenshot** in the Recents action bar of the LineageOS launcher
(Launcher3 / `Launcher3QuickStep`), as a KernelSU / Magisk module. No Xposed / LSPosed needed.

![Clear all next to Screenshot](clearall-module/screenshot_buttons.png)

*Italiano più sotto.*

## How it works

- `clearall-module/patch_launcher.py` takes the launcher APK **of your own device**, adds the button and a few
  lines of code that call the launcher's own `dismissAllTasks()` (the same action as the "Clear all" at the end of
  the task list), rebuilds and signs the APK and packs it as a module.
- The module replaces `/system_ext/priv-app/Launcher3QuickStep/Launcher3QuickStep.apk` (systemless).
- **Safe with ROM updates:** the module stores the fingerprint of the launcher it was built from. If a LineageOS
  update changes the launcher, the module turns itself off at boot (the original launcher comes back) and posts a
  notification: just run the script again on the new launcher.
- Launcher data (home screen layout, widgets) is kept: the launcher has no `sharedUserId`, so Android accepts the
  new signature for a system app and retains its data.
- The resource ids of the original APK are checked after the rebuild: if any changed, the script stops.

### Home button fix

With 3-button navigation the launcher can stop reacting to **Home** while Recents is open, until it restarts: a
Recents animation interrupted halfway leaves its `ContextInitListener` registered, and `Launcher.onNewIntent()` then
believes a gesture is already handling Home. The script releases that listener when the animation ends and makes Home
always close Recents or the app drawer when they are at rest on screen, and end a Recents animation left running
over an app (`HomeButtonFix`). For now this fix is only in
the script, not in the source code of this branch.

### Source code

The button change written in the launcher source code is in this branch (`quickstep/res/layout/overview_actions_container.xml`
and `RecentsView.init()`), for whoever builds their own ROM. **It has not been compiled here** (that needs the
whole Android tree); the module is built from the patched APK, which is what was tested.

## Requirements

- LineageOS 24 with the stock launcher (23 uses the same launcher and should work, but it is untested);
  KernelSU (Next) or Magisk; a metamodule if your KernelSU needs one.
- On the PC: Java 17+, [apktool](https://apktool.org) 2.9+, Android SDK build-tools (zipalign, apksigner, aapt2),
  adb, Python 3.9+.

## Build and install

```sh
adb pull /system_ext/priv-app/Launcher3QuickStep/Launcher3QuickStep.apk
adb pull /system/framework/framework-res.apk
python3 clearall-module/patch_launcher.py Launcher3QuickStep.apk framework-res.apk \
    --apktool /path/to/apktool.jar --build-tools /path/to/android-sdk/build-tools/34.0.0
```

Install the zip it prints with KernelSU / Magisk and reboot. The first minute after boot the module compiles the
launcher once (`speed-profile`). **Uninstall:** remove or disable the module and reboot.

Releases contain ready zips **only for the exact builds listed there**: on any other build the module would just
turn itself off, so build your own.

## Tested on

- OnePlus 15 (`infiniti`), LineageOS 24.0 nightly 2026-12-16, KernelSU Next + meta-overlayfs.

## License

Apache-2.0, like the AOSP / LineageOS launcher this is based on (see the license headers in the source files).

---

## Italiano

Aggiunge il tasto **Cancella tutto** accanto a **Screenshot** nella barra dei recenti del launcher di LineageOS,
con un modulo KernelSU / Magisk, senza Xposed.

- Lo script `clearall-module/patch_launcher.py` lavora sull'APK del **tuo** telefono: aggiunge il tasto, ricompila,
  firma e crea il modulo. Comandi: vedi "Build and install" sopra.
- Se un aggiornamento di LineageOS cambia il launcher, il modulo si spegne da solo, torna il launcher originale e
  arriva una notifica: basta rilanciare lo script sul launcher nuovo.
- Corregge anche il tasto **Home** che, con i tre pulsanti, a volte non fa più niente nella schermata dei recenti.
- La disposizione della home e i widget restano.
- Per toglierlo: disattiva o rimuovi il modulo e riavvia.
