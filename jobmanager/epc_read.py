"""
epc_read.py: what does this EPC say?
====================================
Takes any GS1 EPC apart: ours or one a customer sends. Reads only the number itself, nothing is looked up.

decode_epc (output/generators.py) is for our own tags and assumes a 7-digit company prefix. Other companies' prefixes
are 6 to 12 digits, so here the length is read from the tag (its "partition"). The kinds are the ones the proof builder
can make (static/proofs/label-engine.js), and tests/test_epc_read.py checks that the two agree.
"""
import re

from jobmanager.output.generators import EPC_FILTERS, upc_check_digit

_PREFIX_BITS = (40, 37, 34, 30, 27, 24, 20)              # by partition 0-6: a company prefix of 12 down to 6 digits
_KINDS = {"30": ("SGTIN-96", "a product"), "36": ("SGTIN-198", "a product, letters allowed in the serial"),
          "31": ("SSCC-96", "a shipping case or pallet"), "33": ("GRAI-96", "a returnable asset"),
          "34": ("GIAI-96", "a fixed asset")}
_FILTERS = {"SSCC-96": {0: "all others", 2: "full case for transport", 6: "unit load (pallet)"},
            "GRAI-96": {0: "all others"}, "GIAI-96": {0: "all others", 1: "rail vehicle"}}
_SERIAL_198 = re.compile(r"""[!"%&'()*+,\-./0-9:;<=>?A-Z_a-z]+""")


class _Bad(ValueError):
    """The number starts like an EPC but breaks the GS1 rules. The text is for the person who scanned it."""


class _Bits:
    def __init__(self, epc):
        self.bits, self.at = format(int(epc, 16), f"0{len(epc) * 4}b"), 0

    def take(self, n):
        self.at += n
        return int(self.bits[self.at - n:self.at], 2)

    def digits(self, n, width, what):
        """The next n bits as a number of exactly `width` digits."""
        value = self.take(n)
        if value >= 10 ** width:
            raise _Bad(f"its {what} is too large for {width} digit{'' if width == 1 else 's'}")
        return str(value).zfill(width) if width else ""


def _with_check(body):
    return body + str(upc_check_digit(body))


def _item(b, prefix, room):
    """The rows for the product: pack digit, item number and the UPC, EAN or GTIN they make."""
    ref = b.digits(44 - room, 13 - len(prefix), "item number")
    gtin = _with_check(ref[0] + prefix + ref[1:])
    rows = [("Item number", ref[1:])] if ref[1:] else []
    if ref[0] != "0":
        return [("Pack digit", ref[0]), *rows, ("GTIN", gtin)]
    return [*rows, ("UPC", gtin[2:]) if gtin.startswith("00") else ("EAN", gtin[1:])]


def _serial_198(b):
    chars = [b.take(7) for _ in range(20)]
    text = "".join(map(chr, chars)).rstrip("\0")
    if not _SERIAL_198.fullmatch(text):
        raise _Bad("its serial has a character that isn't allowed" if text else "it has no serial")
    return text


def _rows(kind, epc):
    b = _Bits(epc)
    b.take(8)
    n = b.take(3)
    rows = [("Filter value", f"{n}, {_FILTERS.get(kind, EPC_FILTERS).get(n, 'reserved by GS1')}")]
    partition = b.take(3)
    if partition > 6:
        raise _Bad("it doesn't give a company prefix length that exists")
    length, room = 12 - partition, _PREFIX_BITS[partition]
    prefix = b.digits(room, length, "company prefix")
    rows.append(("Company prefix", f"{prefix} ({length} digits)"))
    if kind.startswith("SGTIN"):
        rows += _item(b, prefix, room)
        rows.append(("Serial", str(b.take(38)) if kind == "SGTIN-96" else _serial_198(b)))
    elif kind == "SSCC-96":
        ref = b.digits(58 - room, 17 - length, "serial")
        rows += [("Serial", ref), ("SSCC", _with_check(ref[0] + prefix + ref[1:]))]
    elif kind == "GRAI-96":
        asset = b.digits(44 - room, 12 - length, "asset type")
        rows += [("Asset type", asset)] if asset else []
        rows += [("GRAI", _with_check(prefix + asset)), ("Serial", str(b.take(38)))]
    else:
        rows.append(("Asset number", str(b.take(82 - room))))
    return length, rows


def read(epc):
    """What an EPC in upper-case hex says, or None when it isn't a GS1 kind read here.
    {kind, about, prefix_digits, rows: [[label, value], ...], problem}. With a problem there are no rows.
    Values are text: a serial can start with 0 or hold letters."""
    epc = epc or ""
    kind, about = _KINDS.get(epc[:2], (None, None))
    if not kind or not re.fullmatch(r"[0-9A-F]+", epc):
        return None
    if kind == "SGTIN-198":                              # 198 bits; readers fill it up with zeros to whole words
        if not 50 <= len(epc) <= 64 or int(epc[49:], 16) & ((1 << (4 * len(epc) - 198)) - 1):
            return None
    elif len(epc) != 24:
        return None
    try:
        length, rows = _rows(kind, epc)
    except _Bad as e:
        return {"kind": kind, "about": about, "prefix_digits": None, "rows": [], "problem": str(e)}
    return {"kind": kind, "about": about, "prefix_digits": length, "rows": [list(r) for r in rows], "problem": None}


def not_ours(says):
    """Why a tag read here can't be one Job Manager numbered, or "" when it could be."""
    a = "a" if says["kind"][0] == "G" else "an"
    if says["problem"]:
        return f"This starts like {a} {says['kind']} EPC, but {says['problem']}. It was misread, or encoded wrong."
    if says["kind"] != "SGTIN-96":
        return f"This tag was not made by Job Manager. It is {a} {says['kind']} EPC, for {says['about']}."
    if says["prefix_digits"] != 7:
        return (f"This tag was not made by Job Manager. It has a {says['prefix_digits']}-digit company prefix, "
                "and ours have 7.")
    return ""
