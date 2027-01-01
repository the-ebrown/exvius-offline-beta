"""Read the game's .cpk art archives, and add files to one without touching the files already in it."""
import struct


def read_utf_val(buf: bytes, p: int, ctype: int, base: int, strings_off: int, data_off: int):
    if ctype in (0, 1):
        return buf[p], p + 1
    if ctype in (2, 3):
        return struct.unpack_from(">H", buf, p)[0], p + 2
    if ctype in (4, 5):
        return struct.unpack_from(">I", buf, p)[0], p + 4
    if ctype in (6, 7):
        return struct.unpack_from(">Q", buf, p)[0], p + 8
    if ctype == 8:
        return struct.unpack_from(">f", buf, p)[0], p + 4
    if ctype == 10:
        so = struct.unpack_from(">I", buf, p)[0]
        end = buf.index(b"\x00", base + strings_off + so)
        return buf[base + strings_off + so : end].decode("utf-8", "replace"), p + 4
    if ctype == 11:
        do, dlen = struct.unpack_from(">II", buf, p)
        return buf[base + data_off + do : base + data_off + do + dlen], p + 8
    raise ValueError(f"Unsupported @UTF column type: {ctype}")


def parse_utf_table(buf: bytes, off: int) -> list[dict]:
    if buf[off : off + 4] != b"@UTF":
        raise ValueError(f"Expected @UTF at 0x{off:x}")
    rows_off, strings_off, data_off, _name_off, ncols, row_len, nrows = struct.unpack_from(">IIIIHHI", buf, off + 8)
    base = off + 8
    cols = []
    p = base + 24
    for _ in range(ncols):
        flags = buf[p]
        p += 1
        so = struct.unpack_from(">I", buf, p)[0]
        p += 4
        end = buf.index(b"\x00", base + strings_off + so)
        cname = buf[base + strings_off + so : end].decode("utf-8", "replace")
        storage, ctype = flags & 0xF0, flags & 0x0F
        const_val = None
        if storage == 0x30:
            const_val, p = read_utf_val(buf, p, ctype, base, strings_off, data_off)
        cols.append((cname, storage, ctype, const_val))
    rows = []
    for r in range(nrows):
        rp = base + rows_off + r * row_len
        row = {}
        for cname, storage, ctype, const_val in cols:
            if storage == 0x50:
                val, rp = read_utf_val(buf, rp, ctype, base, strings_off, data_off)
            elif storage == 0x30:
                val = const_val
            else:
                val = None
            row[cname] = val
        rows.append(row)
    return rows


def build_cpk_toc_utf(rows: list[dict], names_first: int = 0) -> bytes:
    """Build an exact CRIWARE CpkTocInfo @UTF table in the layout of the game's unit archives (0 or 1) or help archives (2)."""
    strings = bytearray(b"<NULL>\x00")
    str_cache: dict[str, int] = {"<NULL>": 0}

    def add_str(s: str) -> int:
        if s in str_cache:
            return str_cache[s]
        off = len(strings)
        strings.extend(s.encode("utf-8") + b"\x00")
        str_cache[s] = off
        return off

    name_off = add_str("CpkTocInfo")
    if names_first:  # most unit archives; unit6 has the empty string before the column names
        for column in ("DirName", "FileName", "FileSize", "ExtractSize", "FileOffset", "ID", "UserString"):
            add_str(column)
            if names_first == 2 and column == "DirName":
                add_str("")
    col_defs = [
        ("DirName", 0x3A, add_str("")),
        ("FileName", 0x5A, None),
        ("FileSize", 0x54, None),
        ("ExtractSize", 0x54, None),
        ("FileOffset", 0x56, None),
        ("ID", 0x54, None),
        ("UserString", 0x3A, add_str("<NULL>")),
    ]
    schema = bytearray()
    for cname, flags, const_val in col_defs:
        schema.append(flags)
        schema.extend(struct.pack(">I", add_str(cname)))
        if (flags & 0xF0) == 0x30:
            schema.extend(struct.pack(">I", const_val))

    row_buf = bytearray()
    for r in rows:
        fn_off = add_str(r["FileName"])
        row_buf.extend(struct.pack(">IIIQI", fn_off, r["FileSize"], r["ExtractSize"], r["FileOffset"], r["ID"]))

    rows_off = 24 + len(schema)
    strings_off = rows_off + len(row_buf)
    data_off = strings_off + len(strings)
    if names_first:
        data_off += -data_off % 8
    body = bytearray()
    body.extend(struct.pack(">IIIIHHI", rows_off, strings_off, data_off, name_off, len(col_defs), 24, len(rows)))
    body.extend(schema)
    body.extend(row_buf)
    body.extend(strings)
    # Pad @UTF payload to 8-byte boundary
    while len(body) % 8:
        body.append(0)
    return b"@UTF" + struct.pack(">I", len(body)) + bytes(body)


def patch_cpk_header_fields(hdr_block: bytearray, updates: dict[str, int]) -> None:
    """Patch integer fields in-place inside the 1-row CpkHeader @UTF at offset 0x10."""
    off = 0x10
    rows_off, strings_off, _data_off, _name_off, ncols, _row_len, _nrows = struct.unpack_from(">IIIIHHI", hdr_block, off + 8)
    base = off + 8
    p = base + 24
    rp = base + rows_off
    for _ in range(ncols):
        flags = hdr_block[p]
        p += 1
        so = struct.unpack_from(">I", hdr_block, p)[0]
        p += 4
        end = hdr_block.index(b"\x00", base + strings_off + so)
        cname = hdr_block[base + strings_off + so : end].decode("utf-8", "replace")
        storage, ctype = flags & 0xF0, flags & 0x0F
        sz = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 10: 4, 11: 8}[ctype]
        if storage == 0x30:
            p += sz
        elif storage == 0x50:
            if cname in updates:
                if ctype in (6, 7):
                    struct.pack_into(">Q", hdr_block, rp, updates[cname])
                elif ctype in (4, 5):
                    struct.pack_into(">I", hdr_block, rp, updates[cname])
                elif ctype in (2, 3):
                    struct.pack_into(">H", hdr_block, rp, updates[cname])
            rp += sz


def unscramble(cpk: bytes) -> bytes:
    """Some archives have their two tables scrambled (the files are not). The game reads both kinds."""
    out = bytearray(cpk)

    def table(at: int) -> None:
        if out[at + 16:at + 20] == b"@UTF":
            return
        key = 0x655F
        for i in range(at + 16, at + 16 + struct.unpack_from("<Q", out, at + 8)[0]):
            out[i] ^= key & 0xFF
            key = key * 0x4115 & 0xFFFFFFFF
        out[at + 4] = 0xFF

    table(0)
    table(parse_utf_table(bytes(out), 0x10)[0]["TocOffset"])
    return bytes(out)


def listing(cpk: bytes) -> dict[str, dict]:
    """File name -> its row in the table of contents, with "at", its position in the archive."""
    header = parse_utf_table(cpk, 0x10)[0]
    start = min(header["TocOffset"], header["ContentOffset"])
    return {r["FileName"]: {**r, "at": r["FileOffset"] + start} for r in parse_utf_table(cpk, header["TocOffset"] + 0x10)}


def read(cpk: bytes, row: dict) -> tuple[bytes, int]:
    """The stored bytes (compressed or not) and the size once unpacked, as add_files takes them."""
    return cpk[row["at"]:row["at"] + row["FileSize"]], row["ExtractSize"]


def add_files(cpk: bytes, new: dict[str, tuple[bytes, int]]) -> bytes:
    header = parse_utf_table(cpk, 0x10)[0]
    toc_at, content_at = header["TocOffset"], header["ContentOffset"]
    old = parse_utf_table(cpk, toc_at + 0x10)
    if toc_at > content_at:
        raise SystemExit("Unsupported archive layout")
    if header.get("ItocOffset"):
        raise SystemExit("This archive also has an index by number, which would be lost: the game couldn't open it")
    toc_size = struct.unpack_from("<Q", cpk, toc_at + 8)[0]
    layouts = [f for f in (0, 1, 2) if build_cpk_toc_utf(old, f) == cpk[toc_at + 16:toc_at + 16 + toc_size]]
    if not layouts:
        raise SystemExit("The table of contents can't be rebuilt exactly, so nothing was added")
    if clash := {r["FileName"] for r in old} & set(new):
        raise SystemExit(f"Already in the archive: {sorted(clash)[:3]}")
    next_id = max(r["ID"] for r in old) + 1
    added = [{"DirName": "", "FileName": name, "FileSize": len(raw), "ExtractSize": size, "FileOffset": 0,
              "ID": next_id + i, "UserString": "<NULL>"} for i, (name, (raw, size)) in enumerate(sorted(new.items()))]
    rows = old + added
    for key in (lambda r: r["FileName"].encode(), lambda r: r["FileName"].upper().encode()):    # the two orders in use
        if old == sorted(old, key=key):
            rows = sorted(rows, key=key)
            break
    else:
        if header["Sorted"]:                    # the game looks names up by their order
            raise SystemExit("This archive is sorted in an unknown way, so nothing was added")
    new_content_at = (toc_at + 16 + len(build_cpk_toc_utf(rows, layouts[0])) + 2047) // 2048 * 2048
    for r in old:
        r["FileOffset"] += new_content_at - content_at
    content = bytearray(cpk[content_at:])
    for r in added:
        content += bytes(-(new_content_at + len(content)) % 8)
        r["FileOffset"] = new_content_at + len(content) - toc_at
        content += new[r["FileName"]][0]
    content += bytes(-len(content) % 8)
    toc = build_cpk_toc_utf(rows, layouts[0])
    toc = b"TOC \xff\0\0\0" + struct.pack("<Q", len(toc)) + toc
    head = bytearray(cpk[:toc_at])
    packed, unpacked = sum(len(raw) for raw, _ in new.values()), sum(size for _, size in new.values())
    patch_cpk_header_fields(head, {
        "FileSize": new_content_at + len(content), "ContentOffset": new_content_at, "ContentSize": len(content),
        "TocSize": len(toc) if header["TocSize"] == toc_size + 16 else new_content_at - toc_at, "EnabledPackedSize": header["EnabledPackedSize"] + packed,
        "EnabledDataSize": header["EnabledDataSize"] + unpacked, "TotalDataSize": len(content),
        "Files": len(rows), "TotalFiles": len(rows)})
    out = bytes(head) + toc + bytes(new_content_at - toc_at - len(toc)) + bytes(content)
    before, after = listing(cpk), listing(out)
    for name in before:
        a, b = before[name], after[name]
        if cpk[a["at"]:a["at"] + a["FileSize"]] != out[b["at"]:b["at"] + b["FileSize"]]:
            raise SystemExit(f"{name} changed")
    if any(read(out, after[name]) != stored for name, stored in new.items()):
        raise SystemExit("An added file doesn't read back")
    return out


def replace_file(cpk: bytes, name: str, raw: bytes) -> bytes:
    """Put raw (not compressed) in place of a file: added at the end, with its row pointing there. All else stays."""
    header = parse_utf_table(cpk, 0x10)[0]
    toc_at, content_at = header["TocOffset"], header["ContentOffset"]
    rows = parse_utf_table(cpk, toc_at + 0x10)
    toc_size = struct.unpack_from("<Q", cpk, toc_at + 8)[0]
    layouts = [f for f in (0, 1, 2) if build_cpk_toc_utf(rows, f) == cpk[toc_at + 16:toc_at + 16 + toc_size]]
    found = [r for r in rows if r["FileName"] == name]
    if toc_at > content_at or not layouts or len(found) != 1:
        raise SystemExit(f"{name} can't be replaced in this archive")
    row, at = found[0], (len(cpk) + 7) // 8 * 8
    grown, unpacked = len(raw) - row["FileSize"], len(raw) - row["ExtractSize"]
    row.update(FileOffset=at - min(toc_at, content_at), FileSize=len(raw), ExtractSize=len(raw))
    toc = build_cpk_toc_utf(rows, layouts[0])
    if len(toc) != toc_size:
        raise SystemExit("The table of contents changed size")
    out = bytearray(cpk) + bytes(at - len(cpk)) + raw
    out += bytes(-len(out) % 8)
    out[toc_at + 16:toc_at + 16 + toc_size] = toc
    head = out[:toc_at]
    patch_cpk_header_fields(head, {
        "FileSize": len(out), "ContentSize": len(out) - content_at, "TotalDataSize": len(out) - content_at,
        "EnabledPackedSize": header["EnabledPackedSize"] + grown, "EnabledDataSize": header["EnabledDataSize"] + unpacked})
    out[:toc_at] = head
    before, after = listing(cpk), listing(out := bytes(out))
    if list(before) != list(after) or read(out, after[name]) != (raw, len(raw)) or any(
            read(cpk, before[n]) != read(out, after[n]) for n in before if n != name):
        raise SystemExit("The archive doesn't read back")
    return out
