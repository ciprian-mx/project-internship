"""Reads the text and the links of a PDF with the standard library only.

A PDF does not hold text, it holds commands that draw letters. This module follows those commands,
notes where every piece of text ends up, and puts pieces on the same line together again. It reads what
word processors, LaTeX and browsers write. Scans hold no letters at all, so they give no text.
"""
import base64
import re
import unicodedata
import zlib

MOST = 60 * 1024 * 1024  # a tiny file must not unpack into gigabytes


class Unreadable(Exception):
    """A sentence for the person that says what to do instead."""


class Name(str):
    pass


class Op(str):
    pass


class Ref(int):
    pass


class Stream:
    def __init__(self, info, start):
        self.info, self.start = info, start


# ---------------------------------------------------------------- the syntax
SPACE = rb"\x00\t\n\x0c\r "
ENDS = SPACE + rb"()<>\[\]{}/%"
TOKEN = re.compile(rb"(?:[" + SPACE + rb"]|%[^\r\n]*)*(?:(?P<num>[+-]*(?:\d+\.?\d*|\.\d+)(?=[" + ENDS + rb"]|$))|/(?P<name>[^" + ENDS + rb"]*)|(?P<str>\()|(?P<open><<|\[)|(?P<hex><[0-9A-Fa-f\s]*>)"
                   rb"|(?P<close>>>|\]|[{}>)])|(?P<op>[^" + ENDS + rb"]+))")
REF = re.compile(rb"\d+[" + SPACE + rb"]+\d+[" + SPACE + rb"]+R(?![A-Za-z])")
ESCAPES = {0x6e: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}


def _string(d, i):
    out, depth, n = bytearray(), 1, len(d)
    while i < n:
        c = d[i]
        i += 1
        if c == 0x5C and i < n:
            c = d[i]
            i += 1
            if c in ESCAPES:
                out.append(ESCAPES[c])
            elif 0x30 <= c <= 0x37:
                j = i
                while j < i + 2 and j < n and 0x30 <= d[j] <= 0x37:
                    j += 1
                out.append(int(d[i - 1:j], 8) & 255)
                i = j
            elif c == 13:
                i += d[i:i + 1] == b"\n"
            elif c != 10:
                out.append(c)
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if not depth:
                break
        out.append(c)
    return bytes(out), i


def value(d, i):
    """(value, position after it). None at the end; closing brackets and commands come back as Op."""
    m = TOKEN.match(d, i)
    if not m:
        return None, len(d)
    kind, i = m.lastgroup, m.end()
    if kind == "num":
        r = REF.match(d, m.start("num"))
        if r:
            return Ref(int(r.group().split()[0])), r.end()
        t = m.group("num").lstrip(b"+")
        t = t[t.rfind(b"-"):] if b"-" in t else t  # "--5" occurs in the wild
        return (float(t) if b"." in t else int(t)), i
    if kind == "name":
        return Name(re.sub(rb"#([0-9A-Fa-f]{2})", lambda x: bytes([int(x.group(1), 16)]), m.group("name")).decode("latin-1")), i
    if kind == "str":
        return _string(d, i)
    if kind == "hex":
        h = re.sub(rb"[^0-9A-Fa-f]", b"", m.group("hex"))
        return bytes.fromhex((h + b"0" * (len(h) % 2)).decode("ascii")), i
    if kind == "open":
        items, closing = [], ">>" if m.group("open") == b"<<" else "]"
        while True:
            v, i = value(d, i)
            if (v is None and i >= len(d)) or (isinstance(v, Op) and v == closing):
                break
            items.append(v)
        if closing == "]":
            return items, i
        return {str(k): v for k, v in zip(items[::2], items[1::2]) if isinstance(k, Name)}, i
    if kind == "close":
        return Op(m.group("close").decode("latin-1")), i
    word = m.group("op")
    if word in (b"true", b"false"):
        return word == b"true", i
    if word == b"null":
        return Name(""), i
    return Op(word.decode("latin-1")), i


def _undo_predictor(data, parms):
    if not isinstance(parms, dict) or int(parms.get("Predictor") or 1) < 10:
        return data
    size = max(1, int(parms.get("Colors") or 1) * int(parms.get("BitsPerComponent") or 8) // 8)
    row, out, before = int(parms.get("Columns") or 1) * size, bytearray(), None
    before = bytearray(row)
    for at in range(0, len(data) - row, row + 1):
        kind, line = data[at], bytearray(data[at + 1:at + 1 + row])
        for i in range(row):
            a, b, c = line[i - size] if i >= size else 0, before[i], before[i - size] if i >= size else 0
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                near = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
                line[i] = (line[i] + near) & 255
        out += line
        before = line
    return bytes(out)


class Document:
    def __init__(self, data):
        if b"%PDF" not in data[:2048]:
            raise Unreadable("This is not a PDF file.")
        self.data, self.where, self.cache = data, {}, {}
        for m in re.finditer(rb"(?<![\d.])(\d+)[" + SPACE + rb"]+\d+[" + SPACE + rb"]+obj(?![A-Za-z])", data):
            num = int(m.group(1))
            self.where[num] = m.end()
            self.cache.pop(num, None)
            if b"/ObjStm" in data[m.end():m.end() + 400]:
                self._unfold(self._at(m.end()))
        if re.search(rb"/Encrypt[" + SPACE + rb"]*(\d+[" + SPACE + rb"]+\d+[" + SPACE + rb"]+R|<<)", data):
            raise Unreadable("This PDF is protected. Save it again without a password, or paste the text.")

    def _unfold(self, box):
        """Newer files keep many small objects in one compressed stream."""
        if not isinstance(box, Stream):
            return
        d, first = self.bytes(box), int(self.get(box.info, "First") or 0)
        numbers = [int(x) for x in d[:first].split()[:2 * int(self.get(box.info, "N") or 0)] if x.isdigit()]
        for num, at in zip(numbers[::2], numbers[1::2]):
            self.where.pop(num, None)
            self.cache[num] = value(d, first + at)[0]

    def _at(self, pos):
        v, i = value(self.data, pos)
        if isinstance(v, dict):
            m = re.compile(rb"[" + SPACE + rb"]*stream(\r\n|\n|\r)?").match(self.data, i)
            if m:
                return Stream(v, m.end())
        return v

    def follow(self, v):
        for _ in range(12):
            if not isinstance(v, Ref):
                return v
            num = int(v)
            if num not in self.cache:
                self.cache[num] = self._at(self.where[num]) if num in self.where else None
            v = self.cache[num]
        return None

    def get(self, box, key):
        box = self.follow(box)
        box = box.info if isinstance(box, Stream) else box
        return self.follow(box.get(key)) if isinstance(box, dict) else None

    def bytes(self, stream):
        stream = self.follow(stream)
        if not isinstance(stream, Stream):
            return b""
        size = self.get(stream.info, "Length")
        d = self.data[stream.start:stream.start + size] if isinstance(size, int) and size >= 0 else b""
        if not isinstance(size, int) or not re.match(rb"\s*endstream", self.data[stream.start + size:stream.start + size + 20]):
            end = self.data.find(b"endstream", stream.start)
            d = self.data[stream.start:end if end >= 0 else len(self.data)]
        filters, parms = self.get(stream.info, "Filter") or [], self.get(stream.info, "DecodeParms") or []
        filters, parms = filters if isinstance(filters, list) else [filters], parms if isinstance(parms, list) else [parms]
        for n, f in enumerate(self.follow(x) for x in filters):
            if f in ("FlateDecode", "Fl"):
                unpacker = zlib.decompressobj()
                try:
                    d = unpacker.decompress(d, MOST)
                except zlib.error:
                    try:
                        d = zlib.decompressobj(-15).decompress(d[2:], MOST)
                    except zlib.error:
                        return b""
                d = _undo_predictor(d, self.follow(parms[n]) if n < len(parms) else None)
            elif f in ("ASCII85Decode", "A85"):
                try:
                    d = base64.a85decode(re.sub(rb"\s|~>.*", b"", d))
                except ValueError:
                    return b""
            elif f in ("ASCIIHexDecode", "AHx"):
                h = re.sub(rb"[^0-9A-Fa-f]", b"", d.split(b">")[0])
                d = bytes.fromhex((h + b"0" * (len(h) % 2)).decode("ascii"))
            else:
                return b""  # a picture, or a way of packing that nobody uses for text any more
        return d

    def pages(self):
        roots = re.findall(rb"/Root[" + SPACE + rb"]+(\d+)[" + SPACE + rb"]+\d+[" + SPACE + rb"]+R", self.data)
        out, seen = [], set()

        def walk(node, inherited):
            key = int(node) if isinstance(node, Ref) else id(node)
            d = self.follow(node)
            if key in seen or not isinstance(d, dict) or len(out) >= 12:
                return
            seen.add(key)
            have = dict(inherited, **{k: d[k] for k in ("Resources",) if k in d})
            kids = self.follow(d.get("Kids"))
            if isinstance(kids, list):
                for k in kids:
                    walk(k, have)
            elif d.get("Contents") is not None or d.get("Type") == "Page":
                out.append(dict(have, **d))
        for r in reversed(roots):
            walk(self.get(Ref(int(r)), "Pages"), {})
            if out:
                return out
        for num in sorted(set(self.where) | set(self.cache)):  # a damaged file: take every page that is there
            d = self.follow(Ref(num))
            if isinstance(d, dict) and d.get("Type") == "Page" and len(out) < 12:
                out.append(d)
        return out


# ---------------------------------------------------------------- fonts
ACCENTS = {"grave": "\u0300", "acute": "\u0301", "circumflex": "\u0302", "tilde": "\u0303", "macron": "\u0304", "breve": "\u0306", "dotaccent": "\u0307", "dieresis": "\u0308", "ring": "\u030a",
           "hungarumlaut": "\u030b", "caron": "\u030c", "cedilla": "\u0327", "ogonek": "\u0328", "commaaccent": "\u0326"}
GLYPHS = {"space": " ", "nbspace": " ", "exclam": "!", "quotedbl": '"', "numbersign": "#", "dollar": "$", "percent": "%", "ampersand": "&", "quotesingle": "'", "parenleft": "(", "parenright": ")", "asterisk": "*",
          "plus": "+", "comma": ",", "hyphen": "-", "sfthyphen": "-", "minus": "-", "period": ".", "slash": "/", "colon": ":", "semicolon": ";", "less": "<", "equal": "=", "greater": ">", "question": "?", "at": "@",
          "bracketleft": "[", "backslash": "\\", "bracketright": "]", "asciicircum": "^", "underscore": "_", "quoteleft": "\u2018", "quoteright": "\u2019", "braceleft": "{", "bar": "|", "braceright": "}",
          "asciitilde": "~", "endash": "\u2013", "emdash": "\u2014", "bullet": "\u2022", "periodcentered": "\u00b7", "ellipsis": "\u2026", "quotedblleft": "\u201c", "quotedblright": "\u201d", "quotesinglbase": "\u201a",
          "quotedblbase": "\u201e", "guillemotleft": "\u00ab", "guillemotright": "\u00bb", "germandbls": "\u00df", "ae": "\u00e6", "AE": "\u00c6", "oe": "\u0153", "OE": "\u0152", "oslash": "\u00f8", "Oslash": "\u00d8",
          "lslash": "\u0142", "Lslash": "\u0141", "dcroat": "\u0111", "Dcroat": "\u0110", "eth": "\u00f0", "Eth": "\u00d0", "thorn": "\u00fe", "Thorn": "\u00de", "dotlessi": "\u0131", "Euro": "\u20ac", "sterling": "\u00a3",
          "copyright": "\u00a9", "registered": "\u00ae", "trademark": "\u2122", "degree": "\u00b0", "section": "\u00a7", "ff": "ff", "fi": "fi", "fl": "fl", "ffi": "ffi", "ffl": "ffl", "f_i": "fi", "f_f": "ff", "f_l": "fl",
          "f_f_i": "ffi", "f_f_l": "ffl", "t_i": "ti", "t_t": "tt", "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}


def glyph(name):
    """The letters behind a glyph's name: "eacute" is é, "uni0151" is ő."""
    name = name.split(".")[0] if name not in (".notdef",) else ""
    if len(name) == 1 or name in GLYPHS:
        return GLYPHS.get(name, name)
    m = re.match(r"^(?:uni((?:[0-9A-F]{4})+)|u([0-9A-F]{4,6}))$", name)
    if m:
        text = m.group(1)
        return "".join(chr(int(text[i:i + 4], 16)) for i in range(0, len(text), 4)) if text else chr(min(int(m.group(2), 16), 0x10FFFF))
    for accent, mark in ACCENTS.items():
        if name.endswith(accent) and len(name) == len(accent) + 1:
            return unicodedata.normalize("NFC", name[0] + mark)
    return ""


def _utf16(h):
    return bytes.fromhex(re.sub(rb"\s", b"", h).decode("ascii").rjust(4, "0")).decode("utf-16-be", "ignore")


def unicode_map(text):
    """The table that says which letters a code of the font stands for."""
    out, pair = {}, rb"<([0-9A-Fa-f\s]+)>\s*"
    for block in re.findall(rb"(?s)beginbfchar(.*?)endbfchar", text):
        for a, b in re.findall(pair + rb"<([0-9A-Fa-f\s]*)>", block):
            out[int(a, 16)] = _utf16(b) if b.strip() else ""
    for block in re.findall(rb"(?s)beginbfrange(.*?)endbfrange", text):
        for a, b, one, many in re.findall(rb"(?s)" + pair + pair + rb"(?:<([0-9A-Fa-f\s]+)>|\[(.*?)\])", block):
            low, high = int(a, 16), int(b, 16)
            if many:
                for n, x in enumerate(re.findall(rb"<([0-9A-Fa-f\s]*)>", many)[:high - low + 1]):
                    out[low + n] = _utf16(x) if x.strip() else ""
            elif one:
                first = _utf16(one)
                for n in range(min(high - low, 65535) + 1):
                    if first:
                        out[low + n] = first[:-1] + chr(min(ord(first[-1]) + n, 0x10FFFF))
    return out


class Font:
    def __init__(self, pdf, d):
        self.wide = pdf.get(d, "Subtype") == "Type0"
        table = pdf.get(d, "ToUnicode")
        self.map, self.widths, self.usual = unicode_map(pdf.bytes(table)) if isinstance(table, Stream) else {}, {}, 500
        self.scale = 0.001
        if self.wide:
            child = (pdf.get(d, "DescendantFonts") or [None])[0]
            self.usual = pdf.get(child, "DW") or 1000
            w, i = pdf.get(child, "W") or [], 0
            while i < len(w) - 1:
                a, b = pdf.follow(w[i]), pdf.follow(w[i + 1])
                if isinstance(b, list):
                    self.widths.update({a + n: pdf.follow(x) for n, x in enumerate(b)})
                    i += 2
                elif i + 2 < len(w):
                    self.widths.update({c: pdf.follow(w[i + 2]) for c in range(a, min(b, a + 65535) + 1)})
                    i += 3
                else:
                    break
            return
        encoding = pdf.get(d, "Encoding")
        base = encoding if isinstance(encoding, str) else pdf.get(encoding, "BaseEncoding")
        codec = "mac_roman" if base == "MacRomanEncoding" else "cp1252"
        self.table = {c: bytes([c]).decode(codec, "ignore") for c in range(32, 256)}
        if base not in ("WinAnsiEncoding", "MacRomanEncoding"):
            self.table.update({0x27: "\u2019", 0x60: "\u2018", 0xAE: "fi", 0xAF: "fl"})
            self._built_in(pdf, d)
        at = 0
        for x in (pdf.get(encoding, "Differences") or []) if isinstance(encoding, dict) else []:
            x = pdf.follow(x)
            if isinstance(x, Name):
                self.table[at] = glyph(x)
                at += 1
            elif isinstance(x, int):
                at = x
        first = pdf.get(d, "FirstChar") or 0
        self.widths = {first + n: pdf.follow(x) for n, x in enumerate(pdf.get(d, "Widths") or [])}
        self.usual = pdf.get(pdf.get(d, "FontDescriptor"), "MissingWidth") or 500
        if pdf.get(d, "Subtype") == "Type3":
            matrix = pdf.get(d, "FontMatrix")
            self.scale = abs(matrix[0]) if matrix and matrix[0] else 0.001

    def _built_in(self, pdf, d):
        """LaTeX fonts bring their own order of letters along."""
        program = pdf.get(pdf.get(d, "FontDescriptor"), "FontFile")
        if isinstance(program, Stream):
            for code, name in re.findall(rb"dup\s+(\d+)\s*/(\S+)\s+put", pdf.bytes(program)[:20000]):
                if int(code) < 256:
                    self.table[int(code)] = glyph(name.decode("latin-1"))

    def read(self, s):
        """[(letters, width, is it the space character)] for a string that is drawn with this font."""
        out = []
        if self.wide:
            for i in range(0, len(s) - 1, 2):
                c = s[i] << 8 | s[i + 1]
                out.append((self.map.get(c, ""), (self.widths.get(c, self.usual) or 0) * self.scale, False))
        else:
            for c in s:
                text = self.map[c] if self.map.get(c) else self.table.get(c, "")
                out.append((text, (self.widths.get(c, self.usual) or 0) * self.scale, c == 32))
        return out


# ---------------------------------------------------------------- drawing
def _times(a, b):
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


SAME = (1, 0, 0, 1, 0, 0)


class Painter:
    """Follows the drawing commands and collects (x, y, x at the end, size, text)."""

    def __init__(self, pdf):
        self.pdf, self.fonts, self.out, self.depth = pdf, {}, [], 0

    def font(self, resources, name):
        ref = (self.pdf.get(resources, "Font") or {}).get(name)
        key = int(ref) if isinstance(ref, Ref) else id(ref)
        if key not in self.fonts:
            d = self.pdf.follow(ref)
            self.fonts[key] = Font(self.pdf, d) if isinstance(d, dict) else None
        return self.fonts[key]

    def draw(self, d, resources, ctm=SAME):
        stack, args, i, n = [], [], 0, len(d)
        font, size, gap, word, stretch, lead, rise = None, 1.0, 0.0, 0.0, 1.0, 0.0, 0.0
        tm = line = SAME

        def show(s):
            nonlocal tm
            if not font or not isinstance(s, bytes):
                return
            text, moved = [], 0.0
            for letters, width, space in font.read(s):
                text.append(letters)
                moved += (width * size + gap + (word if space else 0)) * stretch
            m = _times(tm, ctm)
            tall = abs(size) * ((m[2] ** 2 + m[3] ** 2) ** 0.5 or 1)
            y = m[5] + rise * m[3]
            self.out.append((m[4], y, m[4] + moved * m[0], tall, "".join(text)))
            tm = _times((1, 0, 0, 1, moved, 0), tm)

        while i < n and len(self.out) < 60000:
            v, i = value(d, i)
            if not isinstance(v, Op):
                if v is not None:
                    args.append(v)
                continue
            a, args = args, []
            try:
                if v == "BT":
                    tm = line = SAME
                elif v == "Tf":
                    font, size = self.font(resources, a[0]), float(a[1])
                elif v in ("Td", "TD"):
                    line = tm = _times((1, 0, 0, 1, a[0], a[1]), line)
                    lead = -a[1] if v == "TD" else lead
                elif v == "Tm":
                    line = tm = tuple(a[:6])
                elif v == "T*":
                    line = tm = _times((1, 0, 0, 1, 0, -lead), line)
                elif v == "Tj":
                    show(a[0])
                elif v == "TJ":
                    for x in a[0]:
                        if isinstance(x, bytes):
                            show(x)
                        else:
                            tm = _times((1, 0, 0, 1, -x * 0.001 * size * stretch, 0), tm)
                elif v in ("'", '"'):
                    if v == '"':
                        word, gap = a[0], a[1]
                    line = tm = _times((1, 0, 0, 1, 0, -lead), line)
                    show(a[-1])
                elif v == "Tc":
                    gap = a[0]
                elif v == "Tw":
                    word = a[0]
                elif v == "Tz":
                    stretch = a[0] / 100
                elif v == "TL":
                    lead = a[0]
                elif v == "Ts":
                    rise = a[0]
                elif v == "cm":
                    ctm = _times(tuple(a[:6]), ctm)
                elif v == "q":
                    stack.append((ctm, font, size, gap, word, stretch, lead, rise))
                elif v == "Q" and stack:
                    ctm, font, size, gap, word, stretch, lead, rise = stack.pop()
                elif v == "Do":
                    form = self.pdf.follow((self.pdf.get(resources, "XObject") or {}).get(a[0]))
                    if isinstance(form, Stream) and self.pdf.get(form, "Subtype") == "Form" and self.depth < 6:
                        self.depth += 1
                        self.draw(self.pdf.bytes(form), self.pdf.get(form, "Resources") or resources, _times(tuple(self.pdf.get(form, "Matrix") or SAME), ctm))
                        self.depth -= 1
                elif v == "BI":  # a small picture in the middle of the commands
                    m = re.compile(rb"(?s)\sID\s.*?\sEI(?=\s)").search(d, i)
                    i = m.end() if m else n
            except (IndexError, TypeError, ValueError, KeyError):
                continue


def _beside(lines):
    """Browsers write what stands at the right margin, such as dates, before or after everything else.
    Such a piece goes back to the line that it stands beside. Columns are left alone: their lines share the left edge, not the right one."""
    near = lambda a, b: abs(a - b) < 2
    margin, out, moved = max((x[3] for x in lines), default=0), list(lines), set()
    for n, (text, size, left, right, y) in enumerate(lines):
        if right < 0.93 * margin or len(text) > 60 or sum(near(x[3], right) for x in lines) < sum(near(x[2], left) for x in lines):
            continue
        same = [k for k, x in enumerate(lines) if k != n and k not in moved and abs(x[4] - y) < 0.4 * max(size, 1) and x[3] <= left + 1]
        if same:
            k = max(same, key=lambda i: lines[i][3])
            out[k] = (out[k][0] + "\t" + text,) + out[k][1:]
            moved.add(n)
    return [(x[0], x[1]) for n, x in enumerate(out) if n not in moved]


def _lines(pieces):
    """Puts the pieces of a page together: [(text, size)]. Pieces keep their order in the file, because that follows columns."""
    out, text, end, base, tall, begin = [], "", 0.0, None, 0.0, 0.0

    def flush():
        nonlocal text
        clean = unicodedata.normalize("NFC", re.sub("[\ue000-\uf8ff\u200b\u00ad\ufeff]", " ", text))
        for a, b in (("\ufb00", "ff"), ("\ufb01", "fi"), ("\ufb02", "fl"), ("\ufb03", "ffi"), ("\ufb04", "ffl"), ("\xa0", " ")):
            clean = clean.replace(a, b)
        clean = re.sub(r"\s*\t\s*", "\t", re.sub(r" {2,}", " ", clean)).strip()
        if clean:
            out.append((clean, round(tall, 1), begin, end, base))
        text = ""

    for x, y, stop, size, letters in pieces:
        if not letters:
            continue
        if base is None or abs(y - base) > 0.45 * max(size, tall, 1) or x < end - max(size, 1) * 1.2:
            flush()
            base, tall, begin = y, 0.0, x
        elif x - end > 2.2 * max(size, 1):
            text += "\t"
        elif x - end > 0.16 * max(size, 1) and not text.endswith((" ", "\t")):
            text += " "
        text += letters
        end = stop
        if letters.strip():
            tall = max(tall, size)
    flush()
    return _beside(out)


def read(data):
    """{"lines": [(text, size of the letters)], "links": [addresses]} of a PDF. Raises Unreadable."""
    pdf = Document(data)
    lines, links, painter = [], [], Painter(pdf)
    for page in pdf.pages():
        content = pdf.follow(page.get("Contents"))
        parts = content if isinstance(content, list) else [page.get("Contents")]
        painter.out = []
        painter.draw(b"\n".join(pdf.bytes(x) for x in parts), pdf.follow(page.get("Resources")) or {})
        lines += _lines(painter.out)
        for note in pdf.follow(page.get("Annots")) or []:
            address = pdf.get(pdf.get(note, "A"), "URI")
            if isinstance(address, bytes):
                links.append(address.decode("utf-8", "replace").strip())
    return {"lines": lines, "links": list(dict.fromkeys(links))}
