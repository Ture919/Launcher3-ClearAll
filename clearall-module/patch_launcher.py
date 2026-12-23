#!/usr/bin/env python3
"""Adds a "Clear all" button next to "Screenshot" in the Recents action bar of the LineageOS launcher
(Launcher3QuickStep) and packs it as a KernelSU / Magisk module. It also fixes the Home button that can stop
working in Recents (see "Home button fix" below).

It works on the APK of YOUR device, so the module matches your exact LineageOS build:

    adb pull /system_ext/priv-app/Launcher3QuickStep/Launcher3QuickStep.apk
    adb pull /system/framework/framework-res.apk
    python3 patch_launcher.py Launcher3QuickStep.apk framework-res.apk

Needs: Java 17+, apktool 2.9+ (jar), Android build-tools (zipalign, apksigner, aapt2).
Paths come from the options or from the environment: APKTOOL_JAR, BUILD_TOOLS.
Output: clearall-<build>.zip, to install with KernelSU / Magisk, then reboot.

License: Apache-2.0. The launcher itself is AOSP / LineageOS code under Apache-2.0.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULE_ID = "clearall_recents"
HELPER = "com/android/quickstep/views/ClearAllActionHelper"
RECENTS = "com/android/quickstep/views/RecentsView"
BUTTON_ID = "action_clear_all"


def die(msg):
    sys.exit(f"ERROR: {msg}")


def run(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd))
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-3000:], sep="\n")
        die(f"command failed: {cmd[0]}")
    return r.stdout


def tool(build_tools, name):
    for ext in ("", ".exe", ".bat"):
        p = Path(build_tools) / (name + ext)
        if p.exists():
            return p
    die(f"{name} not found in {build_tools}")


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ---------------------------------------------------------------- resources
def add_resources(dec):
    pub = dec / "res/values/public.xml"
    text = pub.read_text(encoding="utf-8")
    if f'name="{BUTTON_ID}"' in text:
        die("the APK is already patched")
    ids = [(m.group(1), int(m.group(2), 16)) for m in
           re.finditer(r'<public type="id" name="([^"]+)" id="(0x[0-9a-f]+)" />', text)]
    if not ids:
        die("no id resources in public.xml")
    new_id = max(v for _, v in ids) + 1
    if (new_id >> 16) != (ids[0][1] >> 16) or f'id="0x{new_id:08x}"' in text:
        die("no free id after the last one, cannot add the button id")
    last = max(ids, key=lambda x: x[1])
    anchor = f'<public type="id" name="{last[0]}" id="0x{last[1]:08x}" />'
    text = text.replace(anchor, anchor + f'\n    <public type="id" name="{BUTTON_ID}" id="0x{new_id:08x}" />', 1)
    pub.write_text(text, encoding="utf-8")

    idsx = dec / "res/values/ids.xml"
    t = idsx.read_text(encoding="utf-8")
    t = t.replace("</resources>", f'    <id name="{BUTTON_ID}" />\n</resources>', 1)
    idsx.write_text(t, encoding="utf-8")

    strings = (dec / "res/values/strings.xml").read_text(encoding="utf-8")
    if 'name="recents_clear_all"' not in strings:
        die('string "recents_clear_all" not found: unexpected launcher')

    lay = dec / "res/layout/overview_actions_container.xml"
    t = lay.read_text(encoding="utf-8")
    m = re.search(r'<Button android:id="@id/action_screenshot"[^>]*/>', t)
    if not m:
        die("Screenshot button not found in overview_actions_container.xml")
    button = (f'\n        <Button android:id="@id/{BUTTON_ID}" android:layout_width="wrap_content" '
              'android:layout_height="wrap_content" android:text="@string/recents_clear_all" '
              'android:layout_marginStart="@dimen/overview_actions_button_spacing" />')
    lay.write_text(t[:m.end()] + button + t[m.end():], encoding="utf-8")
    return new_id


# ---------------------------------------------------------------- code
HELPER_SMALI = """.class public final L{helper};
.super Ljava/lang/Object;
.source "ClearAllActionHelper.java"

# interfaces
.implements Landroid/view/View$OnClickListener;

# "Clear all" button of the Recents action bar -> RecentsView.dismissAllTasks(View)

# instance fields
.field private final mRecentsView:L{recents};


# direct methods
.method private constructor <init>(L{recents};)V
    .locals 0
    invoke-direct {{p0}}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, L{helper};->mRecentsView:L{recents};
    return-void
.end method

.method public static attach(L{recents};Landroid/view/View;)V
    .locals 2
    if-eqz p1, :done
    const v0, {id}
    invoke-virtual {{p1, v0}}, Landroid/view/View;->findViewById(I)Landroid/view/View;
    move-result-object v0
    if-eqz v0, :done
    new-instance v1, L{helper};
    invoke-direct {{v1, p0}}, L{helper};-><init>(L{recents};)V
    invoke-virtual {{v0, v1}}, Landroid/view/View;->setOnClickListener(Landroid/view/View$OnClickListener;)V
    :done
    return-void
.end method


# virtual methods
.method public onClick(Landroid/view/View;)V
    .locals 1
    iget-object v0, p0, L{helper};->mRecentsView:L{recents};
    invoke-virtual {{v0, p1}}, L{recents};->clearAllFromActionBar(Landroid/view/View;)V
    return-void
.end method
"""


def patch_code(dec, new_id):
    target = root = None
    for d in sorted(dec.glob("smali*")):
        f = d / (RECENTS + ".smali")
        if f.exists():
            target, root = f, d
            break
    if not target:
        die("RecentsView.smali not found")
    s = target.read_text(encoding="utf-8")

    dm = re.search(r"^\.method (.*)dismissAllTasks\(Landroid/view/View;\)V$", s, re.M)
    if not dm:
        die("RecentsView.dismissAllTasks(View) not found: unexpected launcher")
    call = "invoke-direct" if "private" in dm.group(1) else "invoke-virtual"

    im = re.search(r"^\.method public init\(Lcom/android/quickstep/views/OverviewActionsView;.*?^\.end method$",
                   s, re.M | re.S)
    if not im:
        die("RecentsView.init(OverviewActionsView, ...) not found")
    body = im.group(0)
    am = re.search(r"^(\s*)iput-object p1, p0, L" + RECENTS +
                   r";->mActionsView:Lcom/android/quickstep/views/OverviewActionsView;$", body, re.M)
    if not am:
        die("mActionsView assignment not found in init()")
    # one static call with the method's own parameters: no local register is touched
    inject = (f"\n\n{am.group(1)}# Clear all button\n"
              f"{am.group(1)}invoke-static {{p0, p1}}, L{HELPER};->attach(L{RECENTS};Landroid/view/View;)V")
    body = body[:am.end()] + inject + body[am.end():]
    s = s[:im.start()] + body + s[im.end():]

    s = s.rstrip() + f"""


.method public clearAllFromActionBar(Landroid/view/View;)V
    .locals 0
    {call} {{p0, p1}}, L{RECENTS};->dismissAllTasks(Landroid/view/View;)V
    return-void
.end method
"""
    target.write_text(s, encoding="utf-8")
    (root / (HELPER + ".smali")).write_text(
        HELPER_SMALI.format(helper=HELPER, recents=RECENTS, id=f"0x{new_id:08x}"), encoding="utf-8")


# ---------------------------------------------------------------- Home button fix
# With 3-button navigation, opening Recents twice in a row can interrupt the second animation: its
# ContextInitListener then stays registered for ever, Launcher.onNewIntent() believes a gesture is handling the
# Home intent and the Home button does nothing in Recents until the launcher restarts.
#  - releaseListener: the Recents animation is over (it was going to Recents, or it was interrupted before the
#    launcher chose where to go), so the listener is released;
#  - homeHandled: with Recents or the app drawer at rest on screen, no gesture is running: Home must close them.
#    If the launcher is at rest on the home screen but a Recents animation is still running (an app opened by
#    itself while Recents was opening), the app stays on screen: Home ends that animation towards the home screen.
HOMEFIX = "com/android/quickstep/HomeButtonFix"
HOMEFIX_SMALI = """.class public final L{fix};
.super Ljava/lang/Object;
.source "HomeButtonFix.java"


# direct methods
.method public static homeHandled(Lcom/android/launcher3/Launcher;Z)Z
    .locals 3
    if-eqz p1, :keep
    invoke-virtual {{p0}}, Lcom/android/launcher3/Launcher;->getStateManager()Lcom/android/launcher3/statemanager/StateManager;
    move-result-object v0
    sget-object v1, Lcom/android/launcher3/LauncherState;->OVERVIEW:Lcom/android/launcher3/LauncherState;
    invoke-virtual {{v0, v1}}, Lcom/android/launcher3/statemanager/StateManager;->isInStableState(Lcom/android/launcher3/statemanager/BaseState;)Z
    move-result v1
    if-nez v1, :not_handled
    sget-object v1, Lcom/android/launcher3/LauncherState;->ALL_APPS:Lcom/android/launcher3/LauncherState;
    invoke-virtual {{v0, v1}}, Lcom/android/launcher3/statemanager/StateManager;->isInStableState(Lcom/android/launcher3/statemanager/BaseState;)Z
    move-result v1
    if-nez v1, :not_handled
    sget-object v1, Lcom/android/launcher3/LauncherState;->NORMAL:Lcom/android/launcher3/LauncherState;
    invoke-virtual {{v0, v1}}, Lcom/android/launcher3/statemanager/StateManager;->isInStableState(Lcom/android/launcher3/statemanager/BaseState;)Z
    move-result v1
    if-eqz v1, :keep
    invoke-virtual {{p0}}, Lcom/android/launcher3/Launcher;->getOverviewPanel()Landroid/view/View;
    move-result-object v0
    instance-of v1, v0, L{recents};
    if-eqz v1, :keep
    check-cast v0, L{recents};
    invoke-virtual {{v0}}, L{recents};->getRecentsAnimationController()Lcom/android/quickstep/RecentsAnimationController;
    move-result-object v1
    if-eqz v1, :keep
    const-string v1, "HomeButtonFix"
    const-string v2, "Home: ending a Recents animation left running"
    invoke-static {{v1, v2}}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I
    const/4 v1, 0x1
    const/4 v2, 0x0
    invoke-virtual {{v0, v1, v2}}, L{recents};->finishRecentsAnimation(ZLjava/lang/Runnable;)V
    goto :not_handled
    :keep
    return p1
    :not_handled
    const/4 v0, 0x0
    return v0
.end method

.method public static releaseListener(Lcom/android/quickstep/AbsSwipeUpHandler;)V
    .locals 2
    iget-object v0, p0, Lcom/android/quickstep/AbsSwipeUpHandler;->mGestureState:Lcom/android/quickstep/GestureState;
    invoke-virtual {{v0}}, Lcom/android/quickstep/GestureState;->getEndTarget()Lcom/android/quickstep/GestureState$GestureEndTarget;
    move-result-object v0
    if-eqz v0, :release
    sget-object v1, Lcom/android/quickstep/GestureState$GestureEndTarget;->RECENTS:Lcom/android/quickstep/GestureState$GestureEndTarget;
    if-ne v0, v1, :done
    :release
    iget-object v0, p0, Lcom/android/quickstep/AbsSwipeUpHandler;->mContextInitListener:Lcom/android/quickstep/util/ContextInitListener;
    const-string v1, "HomeButtonFix: recents animation finished"
    invoke-virtual {{v0, v1}}, Lcom/android/quickstep/util/ContextInitListener;->unregister(Ljava/lang/String;)V
    :done
    return-void
.end method
"""


def find_smali(dec, cls):
    for d in sorted(dec.glob("smali*")):
        if (d / (cls + ".smali")).exists():
            return d, d / (cls + ".smali")
    die(f"{cls}.smali not found")


def patch_method(path, header, anchor, inject):
    """Adds `inject` right after `anchor` (a regex that must match once) inside the method `header`."""
    s = path.read_text(encoding="utf-8")
    m = re.search(r"^\.method " + re.escape(header) + r"$.*?^\.end method$", s, re.M | re.S)
    if not m:
        die(f"{header} not found in {path.name}: unexpected launcher")
    body = m.group(0)
    found = list(re.finditer(anchor, body, re.M))
    if len(found) != 1:
        die(f"{len(found)} insertion points in {header}, expected 1: unexpected launcher")
    a = found[0]
    body = body[:a.end()] + a.expand(inject) + body[a.end():]
    path.write_text(s[:m.start()] + body + s[m.end():], encoding="utf-8")


def patch_home(dec):
    for cls, member in (("com/android/launcher3/Launcher", ".method public getStateManager()"),
                        ("com/android/launcher3/Launcher", ".method public getOverviewPanel()Landroid/view/View;"),
                        (RECENTS, ".method public finishRecentsAnimation(ZLjava/lang/Runnable;)V"),
                        (RECENTS, ".method public getRecentsAnimationController()"),
                        ("com/android/launcher3/statemanager/StateManager", ".method public isInStableState("),
                        ("com/android/quickstep/util/ContextInitListener", ".method public unregister(")):
        if member not in find_smali(dec, cls)[1].read_text(encoding="utf-8"):
            die(f"{member} not found in {cls}: unexpected launcher")

    _, launcher = find_smali(dec, "com/android/launcher3/Launcher")
    patch_method(launcher, "public onNewIntent(Landroid/content/Intent;)V",
                 r"^    invoke-virtual \{p0, v\d+, v\d+, v\d+, (v\d+)\}, "
                 r"Lcom/android/launcher3/Launcher;->logOnNewIntent\(ZZLjava/lang/String;Z\)V$",
                 r"\n\n    invoke-static {p0, \1}, L" + HOMEFIX +
                 r";->homeHandled(Lcom/android/launcher3/Launcher;Z)Z\n\n    move-result \1")

    root, handler = find_smali(dec, "com/android/quickstep/AbsSwipeUpHandler")
    patch_method(handler, "public onRecentsAnimationFinished(Lcom/android/quickstep/RecentsAnimationController;)V",
                 r"^    \.locals \d+$",
                 r"\n\n    invoke-static {p0}, L" + HOMEFIX +
                 r";->releaseListener(Lcom/android/quickstep/AbsSwipeUpHandler;)V")
    (root / (HOMEFIX + ".smali")).write_text(HOMEFIX_SMALI.format(fix=HOMEFIX, recents=RECENTS), encoding="utf-8")


# ---------------------------------------------------------------- checks
def resource_ids(aapt2, apk):
    out = run([aapt2, "dump", "resources", apk])
    return {m.group(2): m.group(1) for m in re.finditer(r"resource (0x[0-9a-f]+) (\S+)", out)}


def check_ids(aapt2, original, built):
    a, b = resource_ids(aapt2, original), resource_ids(aapt2, built)
    moved = [n for n, v in a.items() if not n.split("/")[-1].startswith("$") and b.get(n) != v]
    if moved:
        die(f"{len(moved)} resource ids changed (e.g. {moved[:3]}): the launcher code would break")
    if f"id/{BUTTON_ID}" not in b:
        die("button id missing in the rebuilt APK")
    inner = sum(1 for n, v in a.items() if n.split("/")[-1].startswith("$") and b.get(n) != v)
    print(f"  resource ids: all kept ({inner} inline drawables renumbered, not referenced by code)")


# ---------------------------------------------------------------- module
def build_module(apk, rom_apk, out_zip, version):
    mod = HERE / "module"
    prop = (f"id={MODULE_ID}\nname=clear all+home fix\nversion=v{version}\nversionCode={version}\n"
            "author=Ture919\n"
            "description=LineageOS launcher with a Clear all button next to Screenshot in Recents and "
            "a fix for the Home button ignored in Recents. "
            "Turns itself off if LineageOS updates the launcher.\n")
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("module.prop", prop)
        z.writestr("rom_sha256", sha256(rom_apk) + "\n")
        for name in ("post-fs-data.sh", "service.sh"):
            z.writestr(name, (mod / name).read_bytes().replace(b"\r\n", b"\n"))
        z.write(apk, "system/system_ext/priv-app/Launcher3QuickStep/Launcher3QuickStep.apk",
                compress_type=zipfile.ZIP_STORED)
        for name in ("update-binary", "updater-script"):
            z.writestr(f"META-INF/com/google/android/{name}",
                       (mod / "META-INF/com/google/android" / name).read_bytes().replace(b"\r\n", b"\n"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("launcher_apk")
    ap.add_argument("framework_res_apk")
    ap.add_argument("--apktool", default=os.environ.get("APKTOOL_JAR"), help="apktool jar (or APKTOOL_JAR)")
    ap.add_argument("--build-tools", default=os.environ.get("BUILD_TOOLS"), help="build-tools dir (or BUILD_TOOLS)")
    ap.add_argument("--keystore", default=str(Path.home() / ".android/debug.keystore"))
    ap.add_argument("--ks-pass", default="android")
    ap.add_argument("--ks-alias", default="androiddebugkey")
    ap.add_argument("--version", type=int, default=1, help="module versionCode")
    ap.add_argument("--out", default=".", help="output folder")
    ap.add_argument("--keep", action="store_true", help="keep the work folder")
    a = ap.parse_args()

    if not a.apktool or not Path(a.apktool).exists():
        die("apktool jar not found: use --apktool or APKTOOL_JAR")
    if not a.build_tools or not Path(a.build_tools).is_dir():
        die("build-tools folder not found: use --build-tools or BUILD_TOOLS")
    if not Path(a.keystore).exists():
        die(f"keystore {a.keystore} not found (any Android SDK creates a debug one; or pass --keystore)")
    zipalign, apksigner, aapt2 = (tool(a.build_tools, n) for n in ("zipalign", "apksigner", "aapt2"))
    rom = Path(a.launcher_apk).resolve()
    fw = Path(a.framework_res_apk).resolve()

    work = Path(tempfile.mkdtemp(prefix="clearall_"))
    try:
        fwdir, dec, b = work / "framework", work / "decoded", work / "build"
        b.mkdir()
        print("1/6 framework and decode")
        run(["java", "-jar", a.apktool, "if", "-t", "device", "-p", fwdir, fw])
        run(["java", "-jar", a.apktool, "d", "-t", "device", "-p", fwdir, "-o", dec, rom])
        print("2/6 resources")
        new_id = add_resources(dec)
        print(f"  button id 0x{new_id:08x}")
        print("3/6 code")
        patch_code(dec, new_id)
        patch_home(dec)
        print("4/6 build, align, sign")
        run(["java", "-jar", a.apktool, "b", "-p", fwdir, "-o", b / "unsigned.apk", dec])
        run([zipalign, "-p", "-f", "4", b / "unsigned.apk", b / "aligned.apk"])
        signed = b / "Launcher3QuickStep.apk"
        run([apksigner, "sign", "--ks", a.keystore, "--ks-pass", f"pass:{a.ks_pass}",
             "--ks-key-alias", a.ks_alias, "--out", signed, b / "aligned.apk"])
        run([apksigner, "verify", signed])
        print("5/6 checks")
        check_ids(aapt2, rom, signed)
        print("6/6 module")
        out = Path(a.out).resolve() / f"clearall-{sha256(rom)[:8]}-v{a.version}.zip"
        build_module(signed, rom, out, a.version)
        print(f"\nDone: {out}\nsha256 {sha256(out)}\nInstall it with KernelSU / Magisk and reboot.")
    finally:
        if a.keep:
            print(f"work folder kept: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
