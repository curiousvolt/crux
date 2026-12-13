"""A small, independent GGUF reader and writer used by the tests (never by the learner's code).

Reading follows the GGUF specification: https://github.com/ggml-org/ggml/blob/master/docs/gguf.md
Writing is used to make small synthetic model files with known contents.
"""
import struct

# Value types in the key-value section.
U8, I8, U16, I16, U32, I32, F32, BOOL, STRING, ARRAY, U64, I64, F64 = range(13)
TYPE_NAMES = {U8: "u8", I8: "i8", U16: "u16", I16: "i16", U32: "u32", I32: "i32", F32: "f32", BOOL: "bool",
              STRING: "string", ARRAY: "array", U64: "u64", I64: "i64", F64: "f64"}
SCALAR = {U8: "<B", I8: "<b", U16: "<H", I16: "<h", U32: "<I", I32: "<i", F32: "<f", BOOL: "<?",
          U64: "<Q", I64: "<q", F64: "<d"}

# Tensor types (ggml_type) that the course handles.
GGML_F32, GGML_F16, GGML_Q8_0, GGML_BF16 = 0, 1, 8, 30
GGML_NAMES = {GGML_F32: "f32", GGML_F16: "f16", GGML_Q8_0: "q8_0", GGML_BF16: "bf16"}
# (elements per block, bytes per block)
GGML_BLOCK = {GGML_F32: (1, 4), GGML_F16: (1, 2), GGML_Q8_0: (32, 34), GGML_BF16: (1, 2)}


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, n):
        if self.pos + n > len(self.data):
            raise ValueError("file ends too early")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def scalar(self, t):
        fmt = SCALAR[t]
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def string(self):
        n = struct.unpack("<Q", self.take(8))[0]
        return self.take(n).decode("utf-8")

    def value(self, t):
        if t == STRING:
            return self.string()
        if t == ARRAY:
            et = self.scalar(U32)
            n = self.scalar(U64)
            return (et, [self.value(et) for _ in range(n)])
        return self.scalar(t)


def read(path_or_bytes, header_only=False):
    """Returns dict: version, kv (list of (key, type, value)), tensors (list of dicts), data_start, alignment."""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        with open(path_or_bytes, "rb") as f:
            data = f.read(64 * 1024 * 1024) if header_only else f.read()
    r = Reader(data)
    if r.take(4) != b"GGUF":
        raise ValueError("not a GGUF file")
    version = r.scalar(U32)
    n_tensors = r.scalar(U64)
    n_kv = r.scalar(U64)
    kv = []
    for _ in range(n_kv):
        key = r.string()
        t = r.scalar(U32)
        kv.append((key, t, r.value(t)))
    tensors = []
    for _ in range(n_tensors):
        name = r.string()
        nd = r.scalar(U32)
        dims = [r.scalar(U64) for _ in range(nd)]
        gt = r.scalar(U32)
        off = r.scalar(U64)
        tensors.append({"name": name, "dims": dims, "type": gt, "offset": off})
    alignment = 32
    for key, t, v in kv:
        if key == "general.alignment" and t == U32:
            alignment = v
    data_start = (r.pos + alignment - 1) // alignment * alignment
    for t in tensors:
        t["abs"] = data_start + t["offset"]
        n = 1
        for d in t["dims"]:
            n *= d
        per, size = GGML_BLOCK.get(t["type"], (1, 0))
        t["nbytes"] = n // per * size
    return {"version": version, "kv": kv, "tensors": tensors, "data_start": data_start,
            "alignment": alignment, "data": data}


def kv_dict(info):
    return {k: v for k, t, v in info["kv"]}


def fmt_float(x):
    """The course's float format: C's %.9g."""
    s = "%.9g" % x
    return s


def kv_line(key, t, v):
    if t == ARRAY:
        et, items = v
        return f"kv {key} array {TYPE_NAMES[et]} {len(items)}"
    if t == STRING:
        return f"kv {key} string {escape(v)}"
    if t == BOOL:
        return f"kv {key} bool {'true' if v else 'false'}"
    if t in (F32, F64):
        return f"kv {key} {TYPE_NAMES[t]} {fmt_float(v)}"
    return f"kv {key} {TYPE_NAMES[t]} {v}"


def escape(s):
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


def info_lines(info):
    lines = [f"version {info['version']}", f"tensors {len(info['tensors'])}", f"kvs {len(info['kv'])}"]
    lines += [kv_line(k, t, v) for k, t, v in info["kv"]]
    for t in info["tensors"]:
        dims = " ".join(str(d) for d in t["dims"])
        lines.append(f"tensor {t['name']} {GGML_NAMES.get(t['type'], str(t['type']))} {dims} {t['abs']}")
    return lines


# ------------------------------------------------------------------ numbers

def f16_to_float(h):
    return struct.unpack("<e", struct.pack("<H", h))[0]


def bf16_to_float(h):
    return struct.unpack("<f", struct.pack("<I", h << 16))[0]


def row_values(info, name, row):
    """Values of one row (the first dimension is the row length) as Python floats (exact float32 values)."""
    t = next(t for t in info["tensors"] if t["name"] == name)
    n = t["dims"][0]
    data = info["data"]
    per, size = GGML_BLOCK[t["type"]]
    start = t["abs"] + row * (n // per) * size
    raw = data[start:start + (n // per) * size]
    if t["type"] == GGML_F32:
        return list(struct.unpack(f"<{n}f", raw))
    if t["type"] == GGML_F16:
        return list(struct.unpack(f"<{n}e", raw))
    if t["type"] == GGML_BF16:
        return [bf16_to_float(h) for h in struct.unpack(f"<{n}H", raw)]
    if t["type"] == GGML_Q8_0:
        out = []
        for b in range(n // 32):
            blk = raw[b * 34:(b + 1) * 34]
            d = struct.unpack("<e", blk[:2])[0]
            qs = struct.unpack("<32b", blk[2:])
            # ggml computes d * q in float32; d is exact in float32 and q is a small integer, so the product
            # is computed in double here and rounded to float32 to match.
            out += [to_f32(d * q) for q in qs]
        return out
    raise ValueError(f"type {t['type']} not handled")


def to_f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


# ------------------------------------------------------------------ writing synthetic files

class Writer:
    def __init__(self, alignment=32, version=3):
        self.kv = []
        self.tensors = []  # (name, dims, type, raw bytes)
        self.alignment = alignment
        self.version = version

    def add(self, key, t, value):
        self.kv.append((key, t, value))

    def tensor(self, name, dims, gtype, raw):
        self.tensors.append((name, dims, gtype, raw))

    @staticmethod
    def _str(s):
        b = s.encode("utf-8")
        return struct.pack("<Q", len(b)) + b

    def _value(self, t, v):
        if t == STRING:
            return self._str(v)
        if t == ARRAY:
            et, items = v
            return struct.pack("<IQ", et, len(items)) + b"".join(self._value(et, x) for x in items)
        return struct.pack(SCALAR[t], v)

    def to_bytes(self):
        out = bytearray(b"GGUF" + struct.pack("<IQQ", self.version, len(self.tensors), len(self.kv)))
        for key, t, v in self.kv:
            out += self._str(key) + struct.pack("<I", t) + self._value(t, v)
        offset = 0
        offsets = []
        for name, dims, gt, raw in self.tensors:
            offsets.append(offset)
            offset += len(raw)
            offset = (offset + self.alignment - 1) // self.alignment * self.alignment
        for (name, dims, gt, raw), off in zip(self.tensors, offsets):
            out += self._str(name) + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims)
            out += struct.pack("<IQ", gt, off)
        while len(out) % self.alignment:
            out += b"\0"
        start = len(out)
        for (name, dims, gt, raw), off in zip(self.tensors, offsets):
            while len(out) < start + off:
                out += b"\0"
            out += raw
        while len(out) % self.alignment:
            out += b"\0"
        return bytes(out)


def quantize_q8_0(values):
    """ggml's reference quantizer (quantize_row_q8_0_ref): d = amax / 127, q = round(x / d)."""
    out = bytearray()
    for b in range(0, len(values), 32):
        block = values[b:b + 32]
        amax = max(abs(x) for x in block)
        d = amax / 127.0
        inv = 1.0 / d if d else 0.0
        qs = [int(round_half_away(x * inv)) for x in block]
        out += struct.pack("<e", d) + struct.pack("<32b", *qs)
    return bytes(out)


def round_half_away(x):
    import math
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)
