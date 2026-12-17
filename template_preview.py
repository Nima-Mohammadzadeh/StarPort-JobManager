"""
Preview pictures pulled out of BarTender .btw files, so the Templates page can show a label
without anyone uploading a screenshot first.

BarTender saves a small picture of the label inside the document. Depending on the BarTender
version the document is an OLE compound file, a zip package, or a flat file, and the picture is
a PNG, JPEG or bitmap. This module looks in all three shapes and returns the largest picture it
can find, or None. It only reads the file. Standard library only (the host has no Pillow).

    find_preview(path)  ->  (bytes, mimetype) or None
"""
import io
import struct
import zipfile

MAX_READ = 64 * 1024 * 1024          # bigger files are read up to this point only
MIN_W, MIN_H = 32, 16                 # skip icons and spacer images
MAX_SIDE = 8000

OLE_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
PNG_SIG = b"\x89PNG\r\n\x1a\n"


# ── image finders: each yields (width, height, bytes, mimetype) ─────────────────
def _pngs(buf):
    i = buf.find(PNG_SIG)
    while i != -1:
        j, w, h, ok = i + 8, 0, 0, False
        while j + 8 <= len(buf):
            (n,), t = struct.unpack(">I", buf[j:j + 4]), buf[j + 4:j + 8]
            if n > len(buf) or not t.isalpha():
                break
            if t == b"IHDR" and n >= 8:
                w, h = struct.unpack(">II", buf[j + 8:j + 16])
            j += 12 + n
            if t == b"IEND":
                ok = j <= len(buf)
                break
        if ok and w and h:
            yield w, h, bytes(buf[i:j]), "image/png"
        i = buf.find(PNG_SIG, i + 8)


_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _jpegs(buf):
    i = buf.find(b"\xFF\xD8\xFF")
    while i != -1:
        j, w, h, end = i + 2, 0, 0, None
        while j + 4 <= len(buf):
            if buf[j] != 0xFF:
                break
            m = buf[j + 1]
            if m == 0xFF:
                j += 1; continue
            if m in (0x01,) or 0xD0 <= m <= 0xD7:
                j += 2; continue
            (n,) = struct.unpack(">H", buf[j + 2:j + 4])
            if n < 2:
                break
            if m in _SOF and j + 9 <= len(buf):
                h, w = struct.unpack(">HH", buf[j + 5:j + 9])
            if m == 0xDA:                                    # start of scan: entropy data until EOI
                k = j + 2 + n
                while True:
                    k = buf.find(b"\xFF", k)
                    if k == -1 or k + 1 >= len(buf):
                        break
                    nx = buf[k + 1]
                    if nx == 0xD9:
                        end = k + 2; break
                    if nx == 0x00 or 0xD0 <= nx <= 0xD7 or nx == 0xFF:
                        k += 1 if nx == 0xFF else 2; continue
                    j = k; break                             # another marker (progressive JPEG)
                if end or k == -1 or k + 1 >= len(buf):
                    break
                continue
            j += 2 + n
        if end and w and h:
            yield w, h, bytes(buf[i:end]), "image/jpeg"
        i = buf.find(b"\xFF\xD8\xFF", (end or i + 3))


def _dib_ok(buf, k):
    """A believable BITMAPINFOHEADER at k? Returns (w, h, pixel_offset, total) or None."""
    if k + 40 > len(buf):
        return None
    size, w, h, planes, bpp, comp, img_size, _, _, used = struct.unpack("<IiiHHIIiiI", buf[k:k + 36])
    if size not in (40, 108, 124) or planes != 1 or bpp not in (1, 4, 8, 24, 32) or comp not in (0, 3):
        return None
    h = abs(h)
    if not (MIN_W <= w <= MAX_SIDE and MIN_H <= h <= MAX_SIDE):
        return None
    colors = (used or (1 << bpp)) if bpp <= 8 else 0
    masks = 12 if comp == 3 and size == 40 else 0
    pix = size + masks + colors * 4
    stride = ((w * bpp + 31) // 32) * 4
    total = pix + stride * h
    if k + total > len(buf) or (img_size and img_size < stride * h - stride):
        return None
    return w, h, pix, total


def _bmps(buf):
    """Bitmaps with a 'BM' file header, and bare DIBs (how Windows stores a clipboard picture)."""
    seen = set()
    i = buf.find(b"BM")
    while i != -1:
        if i + 14 <= len(buf):
            fsize, _, off = struct.unpack("<IIi", buf[i + 2:i + 14])
            d = _dib_ok(buf, i + 14)
            if d and 14 + d[2] <= off <= fsize and i + fsize <= len(buf) + 2:
                seen.add(i + 14)
                yield d[0], d[1], bytes(buf[i:i + max(fsize, 14 + d[3])]), "image/bmp"
        i = buf.find(b"BM", i + 2)
    i = buf.find(b"\x28\x00\x00\x00")
    while i != -1:
        if i not in seen:
            d = _dib_ok(buf, i)
            if d:
                w, h, pix, total = d
                head = b"BM" + struct.pack("<IIi", 14 + total, 0, 14 + pix)
                yield w, h, head + bytes(buf[i:i + total]), "image/bmp"
        i = buf.find(b"\x28\x00\x00\x00", i + 4)


def _images(buf):
    for finder in (_pngs, _jpegs, _bmps):
        try:
            yield from finder(buf)
        except (struct.error, IndexError, ValueError):
            continue


# ── containers ──────────────────────────────────────────────────────────────────
def ole_streams(data):
    """Every stream of an OLE compound file, as bytes. Raises ValueError on a damaged file."""
    if data[:8] != OLE_MAGIC or len(data) < 512:
        raise ValueError("not an OLE file")
    sec_shift, mini_shift = struct.unpack("<HH", data[30:34])
    if sec_shift not in (9, 12) or mini_shift != 6:
        raise ValueError("odd sector size")
    ss, mss = 1 << sec_shift, 1 << mini_shift
    n_fat, first_dir, _, mini_cut, first_mfat, n_mfat, first_difat, n_difat = struct.unpack("<IIIIIIII", data[44:76])
    sec = lambda n: data[ss * (n + 1): ss * (n + 2)]
    nsec = max(0, len(data) // ss - 1)

    difat = list(struct.unpack("<109I", data[76:76 + 436]))
    d, guard = first_difat, 0
    while d < 0xFFFFFFFA and guard < n_difat + 1 and d < nsec:
        vals = struct.unpack(f"<{ss // 4}I", sec(d))
        difat += vals[:-1]; d = vals[-1]; guard += 1
    fat = []
    for s in difat[:n_fat]:
        if s >= nsec:
            raise ValueError("bad FAT sector")
        fat += struct.unpack(f"<{ss // 4}I", sec(s))

    def chain(start, table, limit):
        out, s, seen = [], start, set()
        while s < 0xFFFFFFFA and s < limit:
            if s in seen or s >= len(table):
                break
            seen.add(s); out.append(s); s = table[s]
        return out

    dir_bytes = b"".join(sec(s) for s in chain(first_dir, fat, nsec))
    entries = []
    for k in range(0, len(dir_bytes) - 127, 128):
        e = dir_bytes[k:k + 128]
        kind, start, size = e[66], struct.unpack("<I", e[116:120])[0], struct.unpack("<I", e[120:124])[0]
        entries.append((kind, start, size))
    if not entries or entries[0][0] != 5:
        raise ValueError("no root entry")
    root_start, root_size = entries[0][1], entries[0][2]
    ministream = b"".join(sec(s) for s in chain(root_start, fat, nsec))[:root_size]
    mfat = []
    for s in chain(first_mfat, fat, nsec):
        mfat += struct.unpack(f"<{ss // 4}I", sec(s))

    for kind, start, size in entries[1:]:
        if kind != 2 or not size:
            continue
        if size < mini_cut:
            blob = b"".join(ministream[mss * s: mss * (s + 1)] for s in chain(start, mfat, len(ministream) // mss))
        else:
            blob = b"".join(sec(s) for s in chain(start, fat, nsec))
        yield blob[:size]


def _containers(data):
    """Each OLE stream or zip entry of the file (nothing for a flat file)."""
    if data[:8] == OLE_MAGIC:
        try:
            yield from ole_streams(data)
        except (ValueError, struct.error, IndexError):
            pass
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if info.file_size and info.file_size < MAX_READ:
                        yield z.read(info)
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
            pass


def _largest(buffers):
    best = None
    for buf in buffers:
        for w, h, img, mime in _images(buf):
            if MIN_W <= w <= MAX_SIDE and MIN_H <= h <= MAX_SIDE and (best is None or w * h > best[0]):
                best = (w * h, img, mime)
    return best


def find_preview_in_bytes(data):
    """The largest picture in the file's streams; the raw bytes are only searched when the
    streams hold none (a picture split across OLE sectors only reads right from its stream)."""
    best = _largest(_containers(data)) or _largest([data])
    return (best[1], best[2]) if best else None


def find_preview(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_READ)
    except OSError:
        return None
    return find_preview_in_bytes(data)


EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/bmp": ".bmp"}
