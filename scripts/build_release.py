#!/usr/bin/env python3
"""
Build, patch, sign, sideload, package custom data packs, and publish GitHub Releases
for Exvius Custom (com.exvius.vision.ebrown).

Usage examples:
  # 1. Build & sign a custom APK from the latest upstream APK and update manifests:
  python3 scripts/build_release.py build --tag v0.2.4-custom.1

  # 2. Sideload the built APK onto a connected Android device/emulator via adb:
  python3 scripts/build_release.py install

  # 3. Bundle a folder of modded game files into an overlay .zip pack and add to latest.json:
  python3 scripts/build_release.py pack ./mods/my-units --id custom-units-r1 --tag data-custom-r1

  # 4. Publish the GitHub Release (creates tag + uploads signed APK or pack zip):
  python3 scripts/build_release.py publish --tag v0.2.4-custom.1
"""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import struct
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / ".tools"

# Re-exec inside .tools/venv/bin/python3 automatically if Pillow isn't in current Python
try:
    from PIL import Image
except ImportError:
    venv_dir = TOOLS_DIR / "venv"
    venv_py = venv_dir / "bin" / "python3"
    if venv_py.exists() and Path(sys.prefix).resolve() != venv_dir.resolve():
        os.execv(str(venv_py), [str(venv_py), *sys.argv])
    sys.exit("Pillow is missing. Run: python3 scripts/setup_tools.py")


DPI_BUCKETS = {
    "ldpi": (36, 81),
    "mdpi": (48, 108),
    "hdpi": (72, 162),
    "xhdpi": (96, 216),
    "xxhdpi": (144, 324),
    "xxxhdpi": (192, 432),
}


def load_config() -> dict:
    return json.loads((ROOT / "branding" / "config.json").read_text(encoding="utf-8"))


def find_tool(pattern: str, fallback_cmd: str | None = None) -> str:
    matches = sorted(TOOLS_DIR.glob(pattern))
    if matches:
        return str(matches[-1])
    if fallback_cmd:
        found = shutil.which(fallback_cmd)
        if found:
            return found
    sys.exit(f"Missing required tool ({pattern}). Run: python3 scripts/setup_tools.py")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_keystore(java_bin: str) -> tuple[Path, str, str, str]:
    """Return (keystore_path, alias, storepass, keypass), supporting CI env vars or local keystore/."""
    ks_dir = ROOT / "keystore"
    ks_dir.mkdir(exist_ok=True)

    if os.environ.get("KEYSTORE_BASE64"):
        ks_path = ROOT / ".build" / "ci-signing.jks"
        ks_path.parent.mkdir(parents=True, exist_ok=True)
        ks_path.write_bytes(base64.b64decode(os.environ["KEYSTORE_BASE64"]))
        alias = os.environ["KEY_ALIAS"]
        storepass = os.environ["KEYSTORE_PASSWORD"]
        keypass = os.environ.get("KEY_PASSWORD", storepass)
        return ks_path, alias, storepass, keypass

    cfg_file = ks_dir / "keystore.json"
    ks_file = ks_dir / "exvius-custom.jks"
    if cfg_file.exists() and ks_file.exists():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        return ROOT / cfg["keystore"], cfg["alias"], cfg["storepass"], cfg["keypass"]

    print("Generating new local signing keystore in keystore/exvius-custom.jks...")
    pw = secrets.token_urlsafe(24)
    alias = "exvius-custom"
    keytool = str(Path(java_bin).parent / "keytool")
    subprocess.run(
        [
            keytool,
            "-genkeypair",
            "-v",
            "-keystore",
            str(ks_file),
            "-storetype",
            "PKCS12",
            "-alias",
            alias,
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "10000",
            "-storepass",
            pw,
            "-keypass",
            pw,
            "-dname",
            "CN=Exvius Custom, OU=Modding, O=the-ebrown, L=Local, S=NA, C=US",
        ],
        check=True,
    )
    cfg_file.write_text(
        json.dumps(
            {
                "keystore": "keystore/exvius-custom.jks",
                "alias": alias,
                "storepass": pw,
                "keypass": pw,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    os.chmod(ks_file, 0o600)
    os.chmod(cfg_file, 0o600)
    return ks_file, alias, pw, pw


def find_default_base_apk() -> Path:
    apks = sorted((ROOT / "release").glob("exvius-offline-*-beta.apk"), key=lambda p: p.stat().st_mtime)
    if not apks:
        sys.exit("No upstream base APK found in release/. Pass --base-apk <path>.")
    return apks[-1]


def patch_manifest(manifest_path: Path, cfg: dict) -> None:
    text = manifest_path.read_text(encoding="utf-8")
    old_pkg = cfg["upstream_package_name"]
    new_pkg = cfg["package_name"]
    app_name = cfg["app_name"]

    if old_pkg not in text:
        sys.exit(f"Expected upstream package '{old_pkg}' in AndroidManifest.xml, but it was not found.")

    text = text.replace(old_pkg, new_pkg)
    text = text.replace('android:label="Exvius Offline"', f'android:label="{app_name}"')
    text = text.replace('android:label="Exvius"', f'android:label="{app_name}"')
    orientation = cfg.get("screen_orientation")
    if orientation:
        text = text.replace('android:screenOrientation="portrait"', f'android:screenOrientation="{orientation}"')
    manifest_path.write_text(text, encoding="utf-8")


def patch_apktool_yml(yml_path: Path, version_code: int, version_name: str) -> None:
    text = yml_path.read_text(encoding="utf-8")
    text, n1 = re.subn(r"(^\s*versionCode:\s*)\S+", rf"\g<1>{version_code}", text, flags=re.MULTILINE)
    text, n2 = re.subn(r"(^\s*versionName:\s*).+$", rf"\g<1>{version_name}", text, flags=re.MULTILINE)
    if n1 == 0 or n2 == 0:
        sys.exit("Failed to update versionCode/versionName in apktool.yml.")
    # His small libhorizontal.so is stored, and Apktool then stores every library: 100 MB more to download
    text = re.sub(r"^- so\n", "", text, flags=re.M)
    yml_path.write_text(text, encoding="utf-8")


def patch_smali(work_dir: Path, cfg: dict) -> None:
    upstream_repo = cfg["upstream_repo"]
    fork_repo = cfg["fork_repo"]
    app_name = cfg["app_name"]

    # Find DataUpdates.smali across smali_classes*
    matches = list(work_dir.glob("smali*/com/exvius/local/DataUpdates.smali"))
    if not matches:
        sys.exit("Could not locate com/exvius/local/DataUpdates.smali in decompiled APK.")
    du_path = matches[0]
    du_text = du_path.read_text(encoding="utf-8")

    old_latest = f"https://raw.githubusercontent.com/{upstream_repo}/main/data/latest.json"
    new_latest = f"https://raw.githubusercontent.com/{fork_repo}/main/data/latest.json"
    if old_latest not in du_text:
        sys.exit(f"Expected manifest URL '{old_latest}' not found in DataUpdates.smali.")
    du_text = du_text.replace(old_latest, new_latest)

    # Allow release asset downloads from BOTH upstream (23.4 GB base packs) and fork (APK + custom packs)
    old_assets = f"https://github.com/{upstream_repo}/releases/download/"
    escaped_up = upstream_repo.replace(".", r"\\.")
    escaped_fork = fork_repo.replace(".", r"\\.")
    allowed_regex = rf"https://github\\.com/({escaped_up}|{escaped_fork})/releases/download/.+"

    # Update static field annotation if present
    du_text = du_text.replace(f'"{old_assets}"', f'"{allowed_regex}"', 1) if f'= "{old_assets}"' in du_text else du_text

    # Locate the method body that loads const-string vX, old_assets and switch its startsWith checks to matches()
    pattern = re.compile(
        r'(const-string\s+([vp]\d+),\s*"' + re.escape(old_assets) + r'")(.*?\.end method)',
        re.DOTALL,
    )
    m = pattern.search(du_text)
    if not m:
        sys.exit(f"Could not locate release URL validation constant '{old_assets}' in DataUpdates.smali.")

    reg = m.group(2)
    method_tail = m.group(3)
    sw_pattern = re.compile(
        rf"invoke-virtual \{{([vp]\d+), {re.escape(reg)}\}}, Ljava/lang/String;->startsWith\(Ljava/lang/String;\)Z"
    )
    patched_tail, sw_count = sw_pattern.subn(
        rf"invoke-virtual {{\1, {reg}}}, Ljava/lang/String;->matches(Ljava/lang/String;)Z",
        method_tail,
    )
    if sw_count < 2:
        sys.exit(f"Expected >=2 URL startsWith checks using {reg} in DataUpdates.smali, found {sw_count}.")

    replacement = f'const-string {reg}, "{allowed_regex}"' + patched_tail
    du_text = du_text[: m.start()] + replacement + du_text[m.end() :]
    du_path.write_text(du_text, encoding="utf-8")

    # Update download screen title in DataDownloadActivity.smali
    dda_matches = list(work_dir.glob("smali*/com/exvius/local/DataDownloadActivity.smali"))
    if dda_matches:
        dda_path = dda_matches[0]
        dda_text = dda_path.read_text(encoding="utf-8")
        dda_text = dda_text.replace('"Exvius Offline"', f'"{app_name}"')
        dda_path.write_text(dda_text, encoding="utf-8")


def generate_icons(work_dir: Path, cfg: dict) -> None:
    master_path = ROOT / cfg["icon_master"]
    if not master_path.exists():
        sys.exit(f"Master icon not found at {master_path}")

    master = Image.open(master_path).convert("RGBA")
    bg_rgba = tuple(cfg["icon_background_rgba"])

    for dpi, (legacy_px, adaptive_px) in DPI_BUCKETS.items():
        res_dir = work_dir / "res" / f"drawable-{dpi}"
        res_dir.mkdir(parents=True, exist_ok=True)

        # Legacy launcher icon
        legacy_img = master.resize((legacy_px, legacy_px), Image.Resampling.LANCZOS)
        legacy_img.save(res_dir / "icon.png", "PNG")

        # Adaptive background
        bg_img = Image.new("RGBA", (adaptive_px, adaptive_px), bg_rgba)
        bg_img.save(res_dir / "icon_background.png", "PNG")

        # Adaptive foreground (76/108 inner safe zone matching original APK geometry)
        inner_px = round(adaptive_px * 304 / 432)
        offset = (adaptive_px - inner_px) // 2
        fg_img = Image.new("RGBA", (adaptive_px, adaptive_px), (0, 0, 0, 0))
        fg_inner = master.resize((inner_px, inner_px), Image.Resampling.LANCZOS)
        fg_img.paste(fg_inner, (offset, offset), fg_inner)
        fg_img.save(res_dir / "icon_foreground.png", "PNG")


def patch_aspect_ratio(work_dir: Path, aspect_ratio: str | None) -> None:
    """Optionally pillarbox Cocos2dxActivity's mFrameLayout to a portrait aspect ratio (e.g. '9:18').

    Uses the full screen height (getRealMetrics), because the game draws full screen. getResources() leaves out the
    taskbar: on a 1200x1920 tablet that gave 1039 px instead of 1080, a screen slightly taller than 9:16. The game
    then moved the Depart button down but not its Energy Cost text, so they overlapped.
    """
    if not aspect_ratio or aspect_ratio.lower() in ("full", "none", "off"):
        return
    if ":" not in aspect_ratio:
        sys.exit(f"Invalid --aspect-ratio '{aspect_ratio}'. Expected W:H like '9:18' or '9:19.5' (or 'full').")
    w_str, h_str = aspect_ratio.split(":", 1)
    ratio = float(w_str) / float(h_str)
    if not (0.25 <= ratio <= 1.0):
        sys.exit(f"Invalid portrait --aspect-ratio '{aspect_ratio}': width/height must be between 0.25 and 1.0.")
    ratio_hex = f"0x{struct.unpack('<I', struct.pack('<f', ratio))[0]:08x}"

    matches = list(work_dir.glob("smali*/org/cocos2dx/lib/Cocos2dxActivity.smali"))
    if not matches:
        sys.exit("Could not locate org/cocos2dx/lib/Cocos2dxActivity.smali in decompiled APK.")
    act_path = matches[0]
    text = act_path.read_text(encoding="utf-8")

    needle = (
        "    iget-object v0, p0, Lorg/cocos2dx/lib/Cocos2dxActivity;->mFrameLayout:Lorg/cocos2dx/lib/ResizeLayout;\n\n"
        "    invoke-virtual {p0, v0}, Landroid/app/Activity;->setContentView(Landroid/view/View;)V\n\n"
        "    return-void\n"
        ".end method"
    )
    if needle not in text:
        sys.exit("Could not locate setContentView(mFrameLayout) pattern in Cocos2dxActivity.smali.")

    patched = (
        "    invoke-virtual {p0}, Landroid/app/Activity;->getWindowManager()Landroid/view/WindowManager;\n\n"
        "    move-result-object v3\n\n"
        "    invoke-interface {v3}, Landroid/view/WindowManager;->getDefaultDisplay()Landroid/view/Display;\n\n"
        "    move-result-object v3\n\n"
        "    new-instance v2, Landroid/util/DisplayMetrics;\n\n"
        "    invoke-direct {v2}, Landroid/util/DisplayMetrics;-><init>()V\n\n"
        "    invoke-virtual {v3, v2}, Landroid/view/Display;->getRealMetrics(Landroid/util/DisplayMetrics;)V\n\n"
        "    iget v3, v2, Landroid/util/DisplayMetrics;->widthPixels:I\n\n"
        "    iget v4, v2, Landroid/util/DisplayMetrics;->heightPixels:I\n\n"
        "    invoke-static {v3, v4}, Ljava/lang/Math;->min(II)I\n\n"
        "    move-result v5\n\n"
        "    invoke-static {v3, v4}, Ljava/lang/Math;->max(II)I\n\n"
        "    move-result v6\n\n"
        "    int-to-float v6, v6\n\n"
        f"    const v7, {ratio_hex}\n\n"
        "    mul-float/2addr v6, v7\n\n"
        "    float-to-int v6, v6\n\n"
        "    if-ge v6, v5, :cond_exvius_full\n\n"
        "    new-instance v2, Landroid/widget/FrameLayout;\n\n"
        "    invoke-direct {v2, p0}, Landroid/widget/FrameLayout;-><init>(Landroid/content/Context;)V\n\n"
        "    const/high16 v3, -0x1000000\n\n"
        "    invoke-virtual {v2, v3}, Landroid/view/View;->setBackgroundColor(I)V\n\n"
        "    new-instance v3, Landroid/widget/FrameLayout$LayoutParams;\n\n"
        "    const/4 v4, -0x1\n\n"
        "    const/16 v5, 0x11\n\n"
        "    invoke-direct {v3, v6, v4, v5}, Landroid/widget/FrameLayout$LayoutParams;-><init>(III)V\n\n"
        "    iget-object v0, p0, Lorg/cocos2dx/lib/Cocos2dxActivity;->mFrameLayout:Lorg/cocos2dx/lib/ResizeLayout;\n\n"
        "    invoke-virtual {v0, v3}, Landroid/view/View;->setLayoutParams(Landroid/view/ViewGroup$LayoutParams;)V\n\n"
        "    invoke-virtual {v2, v0}, Landroid/view/ViewGroup;->addView(Landroid/view/View;)V\n\n"
        "    invoke-virtual {p0, v2}, Landroid/app/Activity;->setContentView(Landroid/view/View;)V\n\n"
        "    return-void\n\n"
        "    :cond_exvius_full\n"
        + needle
    )
    field = ".field protected mFrameLayout:"
    if text.count(field) != 1:
        sys.exit("Could not locate the mFrameLayout field in Cocos2dxActivity.smali.")
    act_path.write_text(text.replace(needle, patched, 1).replace(field, ".field public mFrameLayout:"), encoding="utf-8")
    patch_web_pages(work_dir)
    print(f"  Applied centered portrait viewport aspect ratio: {aspect_ratio} (ratio={ratio:.4f})")


def patch_hidden_bars(work_dir: Path) -> None:
    """Don't keep room for hidden system bars on portrait screens that are 9:16 or wider, like our frame.

    Since v0.2.14 the game fits every page between the margins of SaveSlots.titleInsets(), which counts the status and
    navigation bars also while they are hidden. A 9:16 picture has no height to spare: pages were squeezed, and on the
    Clash page the fight ran into the rewards. Taller phones keep his margins; a camera cutout always counts.
    """
    paths = list(work_dir.glob("smali*/com/exvius/local/SaveSlots.smali"))
    if len(paths) != 1:
        sys.exit("Could not locate SaveSlots.smali for the screen margins.")
    text = paths[0].read_text(encoding="utf-8")
    start = text.find(".method public static titleInsets()Ljava/lang/String;")
    method = text[start:text.find(".end method", start)] if start >= 0 else ""
    # v0 = the content view, v5 and v6 = top and bottom margin of the bars, v9 and v10 = free here (set just after)
    spot = re.compile(r"(\n\s+(?:\.line \d+\s+)?sget v9, Landroid/os/Build\$VERSION;->SDK_INT:I\s+const/16 v10, 0x1c\n)")
    bars = [rf"getStableInset{side}\(\)I\s+move-result v\d+\s+(?:\.line \d+\s+)?invoke-static \{{v{r}, v\d+\}}, "
            rf"Ljava/lang/Math;->max\(II\)I\s+move-result v{r}\n" for side, r in (("Top", 5), ("Bottom", 6))]
    if len(spot.findall(method)) != 1 or not all(re.search(b, method[:spot.search(method).start() + 1]) for b in bars):
        sys.exit("SaveSlots.titleInsets() changed: check how the game gets its screen margins.")
    patched = spot.sub(lambda m: """
    invoke-virtual {v0}, Landroid/view/View;->getWidth()I

    move-result v9

    invoke-virtual {v0}, Landroid/view/View;->getHeight()I

    move-result v10

    if-ge v9, v10, :exvius_keep_bars

    mul-int/lit8 v9, v9, 0x10

    mul-int/lit8 v10, v10, 0x9

    if-gt v10, v9, :exvius_keep_bars

    const/4 v5, 0x0

    const/4 v6, 0x0

    :exvius_keep_bars
""" + m[1], method)
    paths[0].write_text(text.replace(method, patched, 1), encoding="utf-8")
    print("  Hidden system bars no longer squeeze the pages on 9:16 screens")


def patch_web_pages(work_dir: Path) -> None:
    """Put the game's web pages (Notices posts) inside the centered frame.

    They are placed with the game's own coordinates but were added to the full screen, so the side bars shifted them left.
    """
    needle = ("    const v3, 0x1020002\n\n"
              "    invoke-virtual {v0, v3}, Landroid/app/Activity;->findViewById(I)Landroid/view/View;\n\n"
              "    move-result-object v0\n\n"
              "    check-cast v0, Landroid/widget/FrameLayout;\n")
    hits = [p for p in work_dir.glob("smali*/com/square_enix/android_googleplay/FFBEWW/webview/LapisWebView$*.smali")
            if needle in p.read_text(encoding="utf-8")]
    if len(hits) != 1:
        sys.exit(f"Expected 1 place that adds the game's web pages to the screen, found {len(hits)}.")
    hits[0].write_text(hits[0].read_text(encoding="utf-8").replace(
        needle, "    iget-object v0, v0, Lorg/cocos2dx/lib/Cocos2dxActivity;->mFrameLayout:Lorg/cocos2dx/lib/ResizeLayout;\n",
        1), encoding="utf-8")
    print("  Web pages now open inside the centered viewport")


def patch_font(work_dir: Path, font_path: str | None) -> None:
    """Optionally bundle a custom .ttf/.otf font and route Cocos2dxBitmap system-font labels to it."""
    if not font_path or font_path.lower() in ("default", "none", "off"):
        return
    src = Path(font_path).expanduser()
    if not src.is_absolute():
        src = (ROOT / src).resolve()
    if not src.exists():
        sys.exit(f"Custom font file not found: {src}")

    asset_rel = f"fonts/{src.name}"
    dst = work_dir / "assets" / asset_rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)

    matches = list(work_dir.glob("smali*/org/cocos2dx/lib/Cocos2dxBitmap.smali"))
    if not matches:
        sys.exit("Could not locate org/cocos2dx/lib/Cocos2dxBitmap.smali in decompiled APK.")
    bmp_path = matches[0]
    text = bmp_path.read_text(encoding="utf-8")

    needle = re.search(r"    :cond_0\n    invoke-static \{p0, v1\}, Lcom/exvius/local/PlayerDisplay;->typeface"
                       r"\(Ljava/lang/String;I\)Landroid/graphics/Typeface;\n", text)
    display = next(work_dir.glob("smali*/com/exvius/local/PlayerDisplay.smali"), None)
    field = ".field private static volatile selected:Landroid/graphics/Typeface;"
    if not needle or not display or field not in (code := display.read_text(encoding="utf-8")):
        sys.exit("Could not locate system-font fallback in Cocos2dxBitmap.newPaint.")
    # Options has a font choice (since v0.2.14). Ours takes the place of the system font; the game's own font still wins
    display.write_text(code.replace(field, field.replace("private", "public")), encoding="utf-8")
    patched = ("    :cond_0\n    sget-object p1, Lcom/exvius/local/PlayerDisplay;->selected:Landroid/graphics/Typeface;\n\n"
               f'    if-nez p1, :cond_chosen\n\n    const-string p0, "{asset_rel}"\n\n    goto :goto_0\n\n'
               + needle[0].replace(":cond_0", ":cond_chosen"))
    bmp_path.write_text(text.replace(needle[0], patched, 1), encoding="utf-8")
    print(f"  Bundled custom UI font: assets/{asset_rel} ({src.stat().st_size:,} bytes)")


def apply_smali_overrides(work_dir: Path) -> None:
    """Copy any optional hand-crafted smali/resource overrides from overrides/apk/ into the decoded tree."""
    overrides_dir = ROOT / "overrides" / "apk"
    if not overrides_dir.exists():
        return
    count = 0
    for src in overrides_dir.rglob("*"):
        if src.is_file():
            rel = src.relative_to(overrides_dir)
            dst = work_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            count += 1
    if count:
        print(f"  Applied {count} custom override file(s) from overrides/apk/")


def patch_friend_ex(work_dir: Path) -> None:
    """Hook custom-rules.apk overlay into GameAssets.attach and single-launch data updates into DataUpdates."""
    # 1. Hook GameAssets.attach to overlay client/custom-rules.apk (if installed) on top of client/game-assets.apk
    game_assets_hits = list(work_dir.glob("smali*/com/exvius/local/GameAssets.smali"))
    if not game_assets_hits:
        raise RuntimeError("GameAssets.smali not found; cannot apply FriendExPatch custom-rules hook")
    ga_path = game_assets_hits[0]
    ga_text = ga_path.read_text(encoding="utf-8")
    if "FriendExPatch;->attachCustomRules" not in ga_text:
        ga_anchor = "    invoke-interface {v2, v1}, Ljava/util/Set;->add(Ljava/lang/Object;)Z"
        if ga_anchor not in ga_text:
            raise RuntimeError(f"Expected anchor not found in {ga_path}")
        ga_inject = (
            "    invoke-static {p0, v1}, Lcom/exvius/local/FriendExPatch;->attachCustomRules(Landroid/content/Context;Landroid/content/res/Resources;)V\n\n"
            + ga_anchor
        )
        ga_path.write_text(ga_text.replace(ga_anchor, ga_inject, 1), encoding="utf-8")
        print(f"  Hooked FriendExPatch.attachCustomRules into {ga_path.relative_to(work_dir)}")

    # 2. Apply discovered data/app updates immediately on Launch 1 instead of waiting for Launch 2
    du_hits = list(work_dir.glob("smali*/com/exvius/local/DataUpdates.smali"))
    if not du_hits:
        raise RuntimeError("DataUpdates.smali not found; cannot apply single-launch update patch")
    du_path = du_hits[0]
    du_text = du_path.read_text(encoding="utf-8")
    call = ("    invoke-static {p0, v1, v0}, Lcom/exvius/local/DataUpdates;->discoverUpdate"
            "(Landroid/content/Context;Ljava/io/File;I)V\n")
    # Where the start goes on with a list it has read, and the register that list is in
    go_on = re.search(r"    :(goto_\w+)\n(?:    \.line \d+\n)?    invoke-static \{v(\d+)\}, Lcom/exvius/local/DataUpdates;"
                      r"->validate\(Lorg/json/JSONObject;\)V", du_text)
    leave = re.search(re.escape(call) + r"\n(?:    \.line \d+\n)?    :(cond_\w+)\n    return v\d+\n", du_text)
    if not go_on or not leave or du_text.count(call) != 1:
        raise RuntimeError(f"Expected discoverUpdate anchor not found in {du_path}")
    json_reg, text_reg = f"v{go_on[2]}", f"v{int(go_on[2]) + 1}"
    du_text = du_text.replace(call, call + f"""
    invoke-virtual {{v1}}, Ljava/io/File;->isFile()Z

    move-result {json_reg}

    if-eqz {json_reg}, :{leave[1]}

    new-instance {json_reg}, Lorg/json/JSONObject;

    invoke-static {{v1}}, Lcom/exvius/local/DataUpdates;->read(Ljava/io/File;)Ljava/lang/String;

    move-result-object {text_reg}

    invoke-direct {{{json_reg}, {text_reg}}}, Lorg/json/JSONObject;-><init>(Ljava/lang/String;)V

    goto :{go_on[1]}
""")
    # Since v0.2.14 he announces "Close and reopen Exvius to install the update": not true here, it installs right away
    du_text = re.sub(r"    invoke-static \{p0, v0, p1, p2\}, Lcom/exvius/local/PlayerDisplay;->updateNotice"
                     r"\(Landroid/content/Context;ZJ\)V\n", "", du_text)
    du_path.write_text(du_text, encoding="utf-8")
    print(f"  Patched single-launch update install into {du_path.relative_to(work_dir)}")


def update_manifests(
    cfg: dict,
    tag: str,
    version: str,
    version_name: str,
    version_code: int,
    apk_filename: str,
    apk_size: int,
    apk_sha256: str,
) -> None:
    fork_repo = cfg["fork_repo"]
    app_url = f"https://github.com/{fork_repo}/releases/download/{tag}/{apk_filename}"

    app_obj = {
        "version": version,
        "versionName": version_name,
        "versionCode": version_code,
        "url": app_url,
        "size": apk_size,
        "sha256": apk_sha256,
    }

    (ROOT / "release" / "app.json").write_text(json.dumps(app_obj, indent=2) + "\n", encoding="utf-8")

    for rel_manifest in ("data/latest.json", "update/latest.json"):
        m_path = ROOT / rel_manifest
        data = json.loads(m_path.read_text(encoding="utf-8"))
        data["app"] = app_obj
        m_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    print(f"  Updated release/app.json, data/latest.json, and update/latest.json -> {app_url}")


def patch_chain_rules_step(lib: Path, cfg: dict) -> None:
    """"chain_rules" in branding/config.json lists "same-unit", "spark", both, or [] for off (docs/chain-rules.md)."""
    rules = cfg.get("chain_rules") or []
    if unknown := set(rules) - {"same-unit", "spark"}:
        sys.exit(f"Unknown chain_rules in branding/config.json: {', '.join(sorted(unknown))}")
    if rules:
        import patch_chain_rules
        patch_chain_rules.apply(lib, same_unit="same-unit" in rules, spark="spark" in rules)
    else:
        print("  Chain rules are off (chain_rules in branding/config.json)")


def patch_clash_step(lib: Path, cfg: dict) -> None:
    import patch_native_clash
    patch_native_clash.apply(lib)


def patch_end_season(work_dir: Path) -> None:
    import build_java
    build_java.patch_smali(work_dir)


def patch_house_rules(work_dir: Path) -> None:
    """After patch_friend_ex, whose call in GameAssets it follows."""
    import build_java
    build_java.patch_house_rules(work_dir)


def patch_clash_layout_step(lib: Path, cfg: dict) -> None:
    import patch_native_clash_layout
    patch_native_clash_layout.apply(lib)


def patch_colosseum_step(lib: Path, cfg: dict) -> None:
    import patch_native_colosseum
    patch_native_colosseum.apply(lib)


def patch_exvius_points_step(lib: Path, cfg: dict) -> None:
    import patch_native_exvius_points
    patch_native_exvius_points.apply(lib)


def patch_notice_tabs_step(lib: Path, cfg: dict) -> None:
    import patch_native_notice_tabs
    patch_native_notice_tabs.apply(lib)


def patch_multitouch_step(lib: Path, cfg: dict) -> None:
    import patch_native_multitouch
    patch_native_multitouch.apply(lib)


def patch_fragment_shops_step(lib: Path, cfg: dict) -> None:
    import patch_native_fragment_shops
    patch_native_fragment_shops.apply(lib)


def patch_event_scoring_step(lib: Path, cfg: dict) -> None:
    import patch_native_event_scoring
    patch_native_event_scoring.apply(lib)


def patch_event_bonus_step(lib: Path, cfg: dict) -> None:
    import patch_native_event_bonus
    patch_native_event_bonus.apply(lib)


def patch_event_switch_step(lib: Path, cfg: dict) -> None:
    import patch_native_event_switch
    patch_native_event_switch.apply(lib)


def patch_tower_espers_step(lib: Path, cfg: dict) -> None:
    import patch_native_tower_espers
    patch_native_tower_espers.apply(lib)


def patch_unit_exp_step(lib: Path, cfg: dict) -> None:
    import patch_native_unit_exp
    patch_native_unit_exp.apply(lib)


def patch_page_text_step(lib: Path, cfg: dict) -> None:
    import patch_native_page_text
    patch_native_page_text.apply(lib)


def patch_release_cutoff_step(lib: Path, cfg: dict) -> None:
    import patch_native_release_cutoff
    patch_native_release_cutoff.apply(lib)


def patch_friend_points_step(lib: Path, cfg: dict) -> None:
    import patch_native_friend_points
    patch_native_friend_points.apply(lib)


# House rules inside libgame.so. Each finds its spot by pattern and exits if it can't, so a build never ships
# without one. Add new ones here: `build` applies them and `check` tries them on a new upstream release.
def patch_menu_button_step(lib: Path, cfg: dict) -> None:
    import patch_native_menu_button
    patch_native_menu_button.apply(lib)


def patch_layout_lookup_step(lib: Path, cfg: dict) -> None:
    import patch_native_layout_lookup
    patch_native_layout_lookup.apply(lib)


NATIVE_PATCHES = [
    ("Chain rules (same unit, spark)", patch_chain_rules_step),
    ("Clash of Wills, Boost Skill HP ticks, friends EX+3", patch_clash_step),
    ("Clash of Wills End Season button, Help in the top row", patch_clash_layout_step),
    ("Colosseum 250 points per win", patch_colosseum_step),
    ("EXVIUS Points rewards repeat every 300", patch_exvius_points_step),
    ("Notices posts in every tab", patch_notice_tabs_step),
    ("Multi-touch in battle", patch_multitouch_step),
    ("Memory Fragment shops while you hold fragments", patch_fragment_shops_step),
    ("World of Visions original points", patch_event_scoring_step),
    ("World of Visions pays every event's unit bonuses", patch_event_bonus_step),
    ("World of Visions screens follow the event you open", patch_event_switch_step),
    ("Tower battles (Soul Palace) get their espers and gear", patch_tower_espers_step),
    ("Folders and menu: parts stay where the page puts them", patch_layout_lookup_step),
    ("House Rules button on the menu page", patch_menu_button_step),
    ("Friend Points (+10 FP with friend unit in all modes)", patch_friend_points_step),
    ("Units get their own EXP bonus", patch_unit_exp_step),
    ("Web pages with normal text size", patch_page_text_step),
    ("Dark Visions Abyss without the release cutoff", patch_release_cutoff_step),
]


def game_libs(work_dir: Path) -> list:
    """libgame.so, and since v0.2.14 libgame_horizontal.so: the same game with landscape layouts, picked in Options."""
    libs = sorted((work_dir / "lib" / "arm64-v8a").glob("libgame*.so"))
    if [lib.name for lib in libs] not in (["libgame.so"], ["libgame.so", "libgame_horizontal.so"]):
        sys.exit(f"Unexpected game libraries: {[lib.name for lib in libs]}")
    return libs


def decode_apk(java_bin: str, apktool_jar: str, base_apk: Path, work_dir: Path) -> None:
    subprocess.run([java_bin, "-Xmx4g", "-jar", apktool_jar, "d", "-f", "-p", str(TOOLS_DIR / "apktool-framework"),
                    "-o", str(work_dir), str(base_apk)], check=True)


def cmd_check(args: argparse.Namespace) -> None:
    """Try every APK patch on an upstream release without building anything; report all that no longer apply."""
    cfg = load_config()
    base_apk = Path(args.base_apk).resolve() if args.base_apk else find_default_base_apk()
    work_dir = ROOT / ".build" / "check_work"
    print(f"=== Checking every Exvius Custom patch against {base_apk.name} ===")
    decode_apk(find_tool("jdk/**/bin/java", "java"), find_tool("apktool.jar"), base_apk, work_dir)
    sys.path.insert(0, str(ROOT / "scripts"))
    steps = [
        ("Package name and app label", lambda: patch_manifest(work_dir / "AndroidManifest.xml", cfg)),
        ("Version numbers", lambda: patch_apktool_yml(work_dir / "apktool.yml", 1, "check")),
        ("Update address and app title", lambda: patch_smali(work_dir, cfg)),
        ("Aspect ratio", lambda: patch_aspect_ratio(work_dir, cfg.get("aspect_ratio"))),
        ("Screen margins", lambda: patch_hidden_bars(work_dir)),
        ("Font", lambda: patch_font(work_dir, args.font or cfg.get("font"))),
        ("Icons", lambda: generate_icons(work_dir, cfg)),
        ("Smali overrides", lambda: apply_smali_overrides(work_dir)),
        ("Custom friends and single-launch updates", lambda: patch_friend_ex(work_dir)),
        ("End Season window", lambda: patch_end_season(work_dir)),
        ("House Rules settings", lambda: patch_house_rules(work_dir)),
        *((f"{name} ({lib.name})", lambda step=step, lib=lib: step(lib, cfg))
          for lib in game_libs(work_dir) for name, step in NATIVE_PATCHES),
    ]
    results = []
    for name, step in steps:
        try:
            step()
            results.append((name, None))
        except (Exception, SystemExit) as e:  # keep going: one run should show everything that needs work
            results.append((name, str(e) or type(e).__name__))
    shutil.rmtree(work_dir, ignore_errors=True)
    print("\nResult:")
    for name, error in results:
        print(f"  {'FAILED' if error else 'ok    '} {name}" + (f"\n         {error}" if error else ""))
    failed = sum(1 for _, error in results if error)
    if failed:
        sys.exit(f"\n{failed} of {len(results)} patches need work before building on {base_apk.name}.")
    print(f"\nAll {len(results)} patches apply to {base_apk.name}.")


def cmd_build(args: argparse.Namespace) -> Path:
    cfg = load_config()
    java_bin = find_tool("jdk/**/bin/java", "java")
    apktool_jar = find_tool("apktool.jar")
    aapt2_bin = find_tool("build-tools/**/aapt2", "aapt2")
    zipalign_bin = find_tool("build-tools/**/zipalign", "zipalign")
    apksigner_jar = find_tool("build-tools/**/lib/apksigner.jar")

    base_apk = Path(args.base_apk).resolve() if args.base_apk else find_default_base_apk()
    manifest_data = json.loads((ROOT / "data" / "latest.json").read_text(encoding="utf-8"))

    tag = args.tag
    version = args.version or tag.lstrip("v")
    version_code = args.version_code or manifest_data["app"]["versionCode"]
    version_name = args.version_name or f"custom.{version}"
    apk_filename = f"exvius-custom-{tag}.apk"

    work_dir = ROOT / ".build" / "apk_work"
    unsigned_apk = ROOT / ".build" / "unsigned.apk"
    aligned_apk = ROOT / ".build" / "aligned.apk"
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    signed_apk = dist_dir / apk_filename
    frame_dir = TOOLS_DIR / "apktool-framework"

    print(f"=== Building {cfg['app_name']} ({cfg['package_name']}) ===")
    print(f"  Base APK    : {base_apk.name}")
    print(f"  Release Tag : {tag}")
    print(f"  Version     : {version} (versionName={version_name}, versionCode={version_code})")

    print("\n[1/5] Decoding base APK with Apktool...")
    decode_apk(java_bin, apktool_jar, base_apk, work_dir)

    print("\n[2/5] Applying branding, package ID, URL rules, and custom icons...")
    patch_manifest(work_dir / "AndroidManifest.xml", cfg)
    patch_apktool_yml(work_dir / "apktool.yml", version_code, version_name)
    patch_smali(work_dir, cfg)
    aspect_ratio = args.aspect_ratio if args.aspect_ratio is not None else cfg.get("aspect_ratio")
    patch_aspect_ratio(work_dir, aspect_ratio)
    patch_hidden_bars(work_dir)
    custom_font = args.font if args.font is not None else cfg.get("font")
    patch_font(work_dir, custom_font)
    generate_icons(work_dir, cfg)
    apply_smali_overrides(work_dir)
    patch_friend_ex(work_dir)
    sys.path.insert(0, str(ROOT / "scripts"))
    patch_end_season(work_dir)
    patch_house_rules(work_dir)
    for _, step in NATIVE_PATCHES:
        for lib in game_libs(work_dir):
            step(lib, cfg)

    print("\n[3/5] Rebuilding APK with Apktool + aapt2...")
    if unsigned_apk.exists():
        unsigned_apk.unlink()
    subprocess.run(
        [
            java_bin,
            "-Xmx4g",
            "-jar",
            apktool_jar,
            "b",
            "--aapt",
            aapt2_bin,
            "-p",
            str(frame_dir),
            "-o",
            str(unsigned_apk),
            str(work_dir),
        ],
        check=True,
    )

    import build_java
    build_java.add_code(unsigned_apk)

    print("\n[4/5] Page-aligning (zipalign) and signing APK (v1/v2/v3)...")
    if aligned_apk.exists():
        aligned_apk.unlink()
    subprocess.run([zipalign_bin, "-p", "-f", "4", str(unsigned_apk), str(aligned_apk)], check=True)

    ks_path, alias, storepass, keypass = ensure_keystore(java_bin)
    if signed_apk.exists():
        signed_apk.unlink()
    subprocess.run(
        [
            java_bin,
            "-jar",
            apksigner_jar,
            "sign",
            "--ks",
            str(ks_path),
            "--ks-key-alias",
            alias,
            "--ks-pass",
            f"pass:{storepass}",
            "--key-pass",
            f"pass:{keypass}",
            "--out",
            str(signed_apk),
            str(aligned_apk),
        ],
        check=True,
    )
    subprocess.run([java_bin, "-jar", apksigner_jar, "verify", "--verbose", str(signed_apk)], check=True)

    apk_size = signed_apk.stat().st_size
    apk_sha256 = sha256_file(signed_apk)

    print("\n[5/5] Updating repository manifests...")
    if not args.no_manifest_update:
        update_manifests(cfg, tag, version, version_name, version_code, apk_filename, apk_size, apk_sha256)

    print("\nBuild complete!")
    print(f"  Output APK : {signed_apk}")
    print(f"  Size       : {apk_size:,} bytes")
    print(f"  SHA-256    : {apk_sha256}")
    return signed_apk


def cmd_install(args: argparse.Namespace) -> None:
    adb_bin = find_tool("platform-tools/adb", "adb")
    if args.apk:
        apk_path = Path(args.apk).resolve()
    else:
        apks = sorted((ROOT / "dist").glob("exvius-custom-*.apk"), key=lambda p: p.stat().st_mtime)
        if not apks:
            sys.exit("No built APK found in dist/. Run `build` first.")
        apk_path = apks[-1]
    print(f"Installing {apk_path.name} via adb...")
    subprocess.run([adb_bin, "install", "-r", str(apk_path)], check=True)


def cmd_pack(args: argparse.Namespace) -> None:
    cfg = load_config()
    src_dir = Path(args.folder).resolve()
    if not src_dir.is_dir():
        sys.exit(f"Folder does not exist: {src_dir}")

    pack_id = args.id
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", pack_id):
        sys.exit("Invalid --id: must match [a-zA-Z0-9_-]{1,80}")

    tag = args.tag
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"exvius-{pack_id}.zip"
    zip_path = dist_dir / zip_name

    unpacked_size = 0
    file_count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(src_dir.rglob("*")):
            if file_path.is_file() and file_path.name != ".DS_Store":
                rel = file_path.relative_to(src_dir).as_posix()
                unpacked_size += file_path.stat().st_size
                file_count += 1
                zf.write(file_path, rel)

    if file_count == 0:
        zip_path.unlink(missing_ok=True)
        sys.exit(f"No files found inside {src_dir}")

    zip_size = zip_path.stat().st_size
    zip_sha = sha256_file(zip_path)
    pack_url = f"https://github.com/{cfg['fork_repo']}/releases/download/{tag}/{zip_name}"

    pack_entry = {
        "id": pack_id,
        "url": pack_url,
        "size": zip_size,
        "unpackedSize": unpacked_size,
        "sha256": zip_sha,
    }

    for rel_manifest in ("data/latest.json", "update/latest.json"):
        m_path = ROOT / rel_manifest
        data = json.loads(m_path.read_text(encoding="utf-8"))
        packs = [p for p in data["packs"] if p["id"] != pack_id]
        packs.append(pack_entry)
        data["packs"] = packs
        data["revision"] = int(data["revision"]) + 1
        today = datetime.now(timezone.utc).strftime("%Y.%m.%d")
        data["version"] = f"{today}.{data['revision']}"
        data["downloadBytes"] = sum(p["size"] for p in packs)
        data["installedBytes"] = sum(p["unpackedSize"] for p in packs)
        m_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    print(f"Created custom data pack: {zip_path} ({file_count} files, {zip_size:,} bytes)")
    print(f"Updated data/latest.json & update/latest.json (pack id='{pack_id}', url='{pack_url}')")


def cmd_publish(args: argparse.Namespace) -> None:
    cfg = load_config()
    gh_bin = find_tool("gh/**/bin/gh", "gh")
    tag = args.tag

    if args.assets:
        assets = [Path(a).resolve() for a in args.assets]
    else:
        default_apk = ROOT / "dist" / f"exvius-custom-{tag}.apk"
        if not default_apk.exists():
            sys.exit(f"Asset {default_apk} not found. Run `build --tag {tag}` first or pass --assets.")
        assets = [default_apk]

    # Verify gh authentication first
    auth = subprocess.run([gh_bin, "auth", "status"], capture_output=True, text=True)
    if auth.returncode != 0:
        sys.exit(
            "GitHub CLI is not authenticated yet.\n"
            f"Run `{gh_bin} auth login` once in your terminal, then re-run this publish command."
        )

    repo = cfg["fork_repo"]
    view = subprocess.run([gh_bin, "release", "view", tag, "--repo", repo], capture_output=True, text=True)
    if view.returncode == 0:
        print(f"Release {tag} already exists on {repo}; uploading assets with --clobber...")
        subprocess.run(
            [gh_bin, "release", "upload", tag, *[str(a) for a in assets], "--clobber", "--repo", repo],
            check=True,
        )
    else:
        title = args.title or f"{cfg['app_name']} {tag}"
        cmd = [gh_bin, "release", "create", tag, *[str(a) for a in assets], "--repo", repo, "--title", title]
        if args.notes_file:
            cmd.extend(["--notes-file", str(Path(args.notes_file).resolve())])
        else:
            cmd.extend(["--notes", args.notes or f"{cfg['app_name']} release `{tag}`."])
        if args.prerelease:
            cmd.append("--prerelease")
        print(f"Creating GitHub Release {tag} on {repo}...")
        subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build, sign, and release Exvius Custom APKs and data packs.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="Patch, rebuild, align, and sign Exvius Custom APK")
    p_build.add_argument("--tag", required=True, help="Release tag, e.g. v0.2.4-custom.1")
    p_build.add_argument("--base-apk", help="Path to upstream APK (defaults to latest in release/)")
    p_build.add_argument("--version", help="Version string for app.json (defaults to tag without leading 'v')")
    p_build.add_argument("--version-name", help="Android versionName (defaults to custom.<version>)")
    p_build.add_argument("--version-code", type=int, help="Android versionCode (defaults to current manifest versionCode)")
    p_build.add_argument("--aspect-ratio", help="Portrait viewport aspect ratio for tablets, e.g. '9:18', '9:19.5', or 'full'")
    p_build.add_argument("--font", help="Path to a .ttf/.otf font to bundle for Cocos2dxBitmap system labels (e.g. branding/HelveticaNeue.ttf)")
    p_build.add_argument("--no-manifest-update", action="store_true", help="Do not update latest.json / app.json")

    p_check = sub.add_parser("check", help="Try every patch on a new upstream APK without building")
    p_check.add_argument("--base-apk", help="Path to upstream APK (defaults to latest in release/)")
    p_check.add_argument("--font", help="Also check the font patch with this .ttf/.otf file")

    p_inst = sub.add_parser("install", help="Install the built APK onto a connected device via adb")
    p_inst.add_argument("--apk", help="Specific APK path (defaults to newest in dist/)")

    p_pack = sub.add_parser("pack", help="Package a folder of modded game files into a release .zip and update latest.json")
    p_pack.add_argument("folder", help="Directory containing files to overlay into game storage")
    p_pack.add_argument("--id", required=True, help="Unique pack ID in latest.json (e.g. custom-units-r1)")
    p_pack.add_argument("--tag", required=True, help="GitHub Release tag that will host this pack zip")

    p_pub = sub.add_parser("publish", help="Create/upload a GitHub Release on your fork via gh CLI")
    p_pub.add_argument("--tag", required=True, help="Release tag, e.g. v0.2.4-custom.1")
    p_pub.add_argument("--title", help="Release title")
    p_pub.add_argument("--notes", help="Inline release notes")
    p_pub.add_argument("--notes-file", help="Markdown file for release notes")
    p_pub.add_argument("--prerelease", action="store_true", help="Mark release as pre-release")
    p_pub.add_argument("--assets", nargs="+", help="Explicit asset paths to upload")

    args = parser.parse_args()
    if args.cmd == "build":
        cmd_build(args)
    elif args.cmd == "check":
        cmd_check(args)
    elif args.cmd == "install":
        cmd_install(args)
    elif args.cmd == "pack":
        cmd_pack(args)
    elif args.cmd == "publish":
        cmd_publish(args)


if __name__ == "__main__":
    main()
