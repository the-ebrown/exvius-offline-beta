#!/usr/bin/env python3
"""Compile the app's own Java code (java/src) and add it to the app. Used by scripts/build_release.py.

java/stubs has the outlines of the Android and app classes it uses, so no Android SDK is needed.
"""
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES, STUBS = ROOT / "java" / "src", ROOT / "java" / "stubs"
BRIDGE = "smali*/com/exvius/local/LocalGameBridge.smali"
METHOD = """
.method public static clashSeason()Z
    .locals 1

    invoke-static {}, Lcom/exvius/local/ClashSeason;->open()Z

    move-result v0

    return v0
.end method
"""


def tool(pattern: str) -> str:
    found = sorted((ROOT / ".tools").glob(pattern))
    if not found:
        sys.exit(f"Missing {pattern} in .tools: run scripts/setup_tools.py")
    return str(found[0])


def patch_smali(work_dir: Path) -> None:
    """Lets the game call ClashSeason, and checks that the app still has everything java/src uses."""
    found = list(work_dir.glob(BRIDGE))
    if len(found) != 1 or "clashSeason" in (text := found[0].read_text(encoding="utf-8")):
        sys.exit("End Season: LocalGameBridge is missing or already changed")
    for name in ("SaveSlots", "SaveTransferActivity"):
        smali = next(work_dir.glob(f"smali*/com/exvius/local/{name}.smali")).read_text(encoding="utf-8")
        stub = (STUBS / f"com/exvius/local/{name}.java").read_text(encoding="utf-8")
        for method, args in re.findall(r"static native \S+ (\w+)\(([^)]*)\)", stub):
            kinds = {"Context": "Landroid/content/Context;", "Activity": "Landroid/app/Activity;", "int": "I",
                     "boolean": "Z", "String": "Ljava/lang/String;", "byte[]": "[B", "byte[][]": "[[B"}
            wanted = f"{method}({''.join(kinds[a.split()[0]] for a in args.split(',') if a.strip())})"
            if not re.search(rf"^\.method .*static .*{re.escape(wanted)}", smali, re.M):
                sys.exit(f"End Season: the app's {name} no longer has {wanted}")
    found[0].write_text(text.rstrip("\n") + "\n" + METHOD, encoding="utf-8")
    assets = work_dir / "assets"
    assets.mkdir(exist_ok=True)
    shutil.copy(ROOT / "mods/clash/season_rewards.json", assets / "clash_season_rewards.json")
    print("  End Season: the game can open its window, reward list added")


def add_code(apk: Path) -> None:
    """Compiles java/src and adds it to the unsigned APK as one more classesN.dex."""
    with tempfile.TemporaryDirectory() as tmp:
        stubs, classes, dex = (Path(tmp) / n for n in ("stubs", "classes", "dex"))
        for d in (stubs, classes, dex):
            d.mkdir()
        javac = [tool("jdk/**/bin/javac"), "-nowarn", "-Xlint:-options", "--release", "8", "-encoding", "UTF-8"]
        subprocess.run([*javac, "-d", str(stubs), *map(str, STUBS.rglob("*.java"))], check=True)
        subprocess.run([*javac, "-cp", str(stubs), "-d", str(classes), *map(str, SOURCES.rglob("*.java"))], check=True)
        subprocess.run([tool("jdk/**/bin/java"), "-cp", tool("build-tools/**/lib/d8.jar"), "com.android.tools.r8.D8",
                        "--release", "--min-api", "24", "--no-desugaring", "--output", str(dex),
                        *map(str, classes.rglob("*.class"))], check=True)
        # Written out as a new file: adding to Apktool's one leaves its two lists of contents different.
        whole = Path(tmp) / "app.apk"
        with zipfile.ZipFile(apk) as old, zipfile.ZipFile(whole, "w", zipfile.ZIP_DEFLATED) as new:
            used = [int(m[1] or 1) for n in old.namelist() if (m := re.fullmatch(r"classes(\d*)\.dex", n))]
            if sorted(used) != list(range(1, len(used) + 1)):
                sys.exit(f"Unexpected code files in the app: {sorted(used)}")
            for entry in old.infolist():
                info = zipfile.ZipInfo(entry.filename, (1981, 1, 1, 1, 1, 2))
                info.compress_type, info.external_attr = entry.compress_type, entry.external_attr
                new.writestr(info, old.read(entry))
            info = zipfile.ZipInfo(name := f"classes{len(used) + 1}.dex", (1981, 1, 1, 1, 1, 2))
            info.compress_type = zipfile.ZIP_DEFLATED
            new.writestr(info, (dex / "classes.dex").read_bytes())
        shutil.move(whole, apk)
    print(f"  Added java/src to the app as {name}")
