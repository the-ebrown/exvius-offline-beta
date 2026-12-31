#!/usr/bin/env python3
"""Look into Elvlin's data packs, and take single files out of them, without downloading whole packs (about 25 GB).

A zip has its list of files at the end, and GitHub serves any part of a release file, so only the list and the wanted
files are read. Lists and files are kept in .build/upstream, by the pack's sha256. Used by scripts/new_release.py.

  python3 scripts/upstream_packs.py PATTERN    which packs have files like this (a regular expression), newest last
"""
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".build" / "upstream"
BLOCK = 1 << 18


class Remote(io.RawIOBase):
    """A file on a server, read in parts. Reading in order fetches ever larger parts."""

    def __init__(self, url: str, size: int):
        self.url, self.size, self.at, self.start, self.data, self.grow = url, size, 0, 0, b"", BLOCK

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.at

    def seek(self, to, whence=0):
        self.at = to + (0, self.at, self.size)[whence]
        return self.at

    def fetch(self, start: int, end: int) -> bytes:
        for attempt in range(4):
            try:
                ask = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end - 1}"})
                with urllib.request.urlopen(ask, timeout=60) as r:
                    if r.status != 206:
                        sys.exit(f"{self.url} can't be read in parts")
                    data = r.read()
                if len(data) == end - start:
                    return data
            except OSError as e:
                if attempt == 3:
                    sys.exit(f"{self.url}: {e}")
            time.sleep(2 ** attempt)
        sys.exit(f"{self.url}: incomplete download")

    def read(self, n=-1):
        n = self.size - self.at if n is None or n < 0 else min(n, self.size - self.at)
        if n <= 0:
            return b""
        inside = self.at - self.start
        if not 0 <= inside <= len(self.data) - n:
            onward = 0 <= inside <= len(self.data)          # reading on, past the end of the part we have
            kept = self.data[inside:] if onward else b""
            self.grow = min(self.grow * 2, BLOCK * 64) if onward else BLOCK
            start = self.at + len(kept)
            self.data = kept + self.fetch(start, min(start + max(n, self.grow), self.size))
            self.start, inside = self.at, 0
        self.at += n
        return self.data[inside:inside + n]

    def readinto(self, b):
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


class Pack:
    def __init__(self, entry: dict):
        self.id, self.url, self.size, self.sha = entry["id"], entry["url"], entry["size"], entry["sha256"]
        self.ours = "/the-ebrown/" in self.url
        self.local = next((p for p in (ROOT / "dist" / f"exvius-{self.id}.zip", ROOT / ".build" / f"exvius-{self.id}.zip")
                           if p.is_file() and p.stat().st_size == self.size), None)
        self._files = None

    def open(self) -> zipfile.ZipFile:
        return zipfile.ZipFile(self.local or Remote(self.url, self.size))

    @property
    def files(self) -> dict:
        """{name in the pack: CRC of its content}"""
        if self._files is None:
            kept = CACHE / "lists" / f"{self.sha}.json"
            if kept.is_file():
                self._files = json.loads(kept.read_text(encoding="utf-8"))
            else:
                with self.open() as z:
                    self._files = {i.filename: i.CRC for i in z.infolist() if not i.is_dir()}
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_text(json.dumps(self._files), encoding="utf-8")
        return self._files

    def get(self, name: str) -> Path:
        path = CACHE / "files" / self.sha[:16] / name
        if not path.is_file() or zlib.crc32(path.read_bytes()) != self.files[name]:
            path.parent.mkdir(parents=True, exist_ok=True)
            with self.open() as z:
                path.write_bytes(z.read(name))            # zipfile checks the CRC
        return path


def newest(packs: list, pattern: str) -> tuple | None:
    """The last pack in the list with a file like this, and its name there. With several, the highest number after Ver."""
    for pack in reversed(packs):
        if names := [n for n in pack.files if re.fullmatch(pattern, n)]:
            return pack, max(names, key=lambda n: [int(x) for x in re.findall(r"Ver(\d+)_", n)])
    return None


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for entry in json.loads((ROOT / "data" / "latest.json").read_text(encoding="utf-8"))["packs"]:
        for found in sorted(n for n in Pack(entry).files if re.search(sys.argv[1], n)):
            print(f"{entry['id']:28}{found}")
