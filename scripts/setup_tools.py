#!/usr/bin/env python3
"""Bootstrap portable local Android & GitHub release tools into .tools/ (no sudo required)."""

import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / ".tools"


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "exvius-custom-setup/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download(url: str, dest: Path) -> None:
    print(f"  -> Downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "exvius-custom-setup/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def chmod_exec_tree(directory: Path) -> None:
    for p in directory.rglob("*"):
        if p.is_file() and (p.parent.name in ("bin", "lib", "libexec") or p.name in ("zipalign", "apksigner", "adb", "aapt", "aapt2", "d8", "gh", "java", "keytool")):
            p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def setup_venv() -> None:
    venv_dir = TOOLS_DIR / "venv"
    pip_bin = venv_dir / "bin" / "pip"
    if not pip_bin.exists():
        print("[1/5] Creating Python virtualenv...")
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    print("[1/5] Installing Pillow and Capstone into .tools/venv...")
    subprocess.run([str(pip_bin), "install", "--quiet", "--upgrade", "pillow", "capstone"], check=True)


def setup_jdk() -> None:
    jdk_dir = TOOLS_DIR / "jdk"
    if list(jdk_dir.glob("**/bin/java")):
        print("[2/5] JDK already installed.")
        return
    print("[2/5] Downloading Adoptium Temurin OpenJDK 21...")
    arch = "aarch64" if platform.machine() == "arm64" else "x64"
    os_name = "mac" if sys.platform == "darwin" else "linux"
    url = f"https://api.adoptium.net/v3/binary/latest/21/ga/{os_name}/{arch}/jdk/hotspot/normal/eclipse"
    archive = TOOLS_DIR / "jdk21.tar.gz"
    download(url, archive)
    jdk_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(jdk_dir)
    archive.unlink()
    chmod_exec_tree(jdk_dir)


def setup_apktool() -> None:
    jar_path = TOOLS_DIR / "apktool.jar"
    if jar_path.exists():
        print("[3/5] apktool.jar already installed.")
        return
    print("[3/5] Fetching latest Apktool release...")
    rel = fetch_json("https://api.github.com/repos/iBotPeaches/Apktool/releases/latest")
    jar_asset = next(a for a in rel["assets"] if a["name"].endswith(".jar"))
    download(jar_asset["browser_download_url"], jar_path)


def setup_android_tools() -> None:
    bt_dir = TOOLS_DIR / "build-tools"
    pt_dir = TOOLS_DIR / "platform-tools"
    if list(bt_dir.glob("**/zipalign")) and (pt_dir / "adb").exists():
        print("[4/5] Android build-tools and platform-tools already installed.")
        return

    print("[4/5] Fetching Android build-tools and platform-tools from Google...")
    host_os = "macosx" if sys.platform == "darwin" else "linux"
    # Parse Google's official repository manifest for a matching build-tools zip
    req = urllib.request.Request(
        "https://dl.google.com/android/repository/repository2-1.xml",
        headers={"User-Agent": "exvius-custom-setup/1.0"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)

    bt_candidates = []
    for pkg in root.iter():
        if pkg.tag.endswith("remotePackage") and pkg.attrib.get("path", "").startswith("build-tools;"):
            ver_str = pkg.attrib["path"].split(";")[1]
            # Prefer 34.x or 35.x stable (no rc/preview)
            if "-" in ver_str:
                continue
            for arch_el in pkg.iter():
                if arch_el.tag.endswith("archive"):
                    host_el = next((c for c in arch_el.iter() if c.tag.endswith("host-os")), None)
                    arch_cpu_el = next((c for c in arch_el.iter() if c.tag.endswith("host-arch")), None)
                    url_el = next((c for c in arch_el.iter() if c.tag.endswith("url")), None)
                    if host_el is not None and host_el.text == host_os and url_el is not None:
                        cpu = arch_cpu_el.text if arch_cpu_el is not None else "any"
                        want_cpu = "arm64" if platform.machine() == "arm64" else "x64"
                        if cpu in ("any", want_cpu, "x86_64"):
                            parts = tuple(int(x) for x in ver_str.split("."))
                            bt_candidates.append((parts, url_el.text))

    bt_candidates.sort(reverse=True)
    if not bt_candidates:
        bt_zip_name = f"build-tools_r34-{host_os}.zip"
    else:
        # Pick latest <= 35
        chosen = next((u for v, u in bt_candidates if v[0] <= 35), bt_candidates[0][1])
        bt_zip_name = chosen

    if not list(bt_dir.glob("**/zipalign")):
        bt_zip = TOOLS_DIR / bt_zip_name
        download(f"https://dl.google.com/android/repository/{bt_zip_name}", bt_zip)
        bt_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(bt_zip) as zf:
            zf.extractall(bt_dir)
        bt_zip.unlink()
        chmod_exec_tree(bt_dir)

    if not (pt_dir / "adb").exists():
        pt_os = "darwin" if sys.platform == "darwin" else "linux"
        pt_zip = TOOLS_DIR / "platform-tools.zip"
        download(f"https://dl.google.com/android/repository/platform-tools-latest-{pt_os}.zip", pt_zip)
        with zipfile.ZipFile(pt_zip) as zf:
            zf.extractall(TOOLS_DIR)
        pt_zip.unlink()
        chmod_exec_tree(pt_dir)


def setup_gh() -> None:
    gh_dir = TOOLS_DIR / "gh"
    if list(gh_dir.glob("**/bin/gh")):
        print("[5/5] GitHub CLI (gh) already installed.")
        return
    print("[5/5] Fetching latest GitHub CLI (gh)...")
    rel = fetch_json("https://api.github.com/repos/cli/cli/releases/latest")
    if sys.platform == "darwin":
        arch_tag = "macOS_arm64" if platform.machine() == "arm64" else "macOS_amd64"
        asset = next(a for a in rel["assets"] if arch_tag in a["name"] and a["name"].endswith(".zip"))
        archive = TOOLS_DIR / asset["name"]
        download(asset["browser_download_url"], archive)
        gh_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(gh_dir)
        archive.unlink()
    else:
        asset = next(a for a in rel["assets"] if "linux_amd64.tar.gz" in a["name"])
        archive = TOOLS_DIR / asset["name"]
        download(asset["browser_download_url"], archive)
        gh_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:gz") as tf:
            tf.extractall(gh_dir)
        archive.unlink()
    chmod_exec_tree(gh_dir)


def main() -> None:
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    setup_venv()
    setup_jdk()
    setup_apktool()
    setup_android_tools()
    setup_gh()
    print("\nAll tools installed successfully in .tools/!")


if __name__ == "__main__":
    main()
