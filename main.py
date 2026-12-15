"""Fastest run-length encoder.

Reads the single input file from $MAKEFUN_INPUT_DIR (fallback /input) and
writes the encoded line to $MAKEFUN_OUTPUT_DIR/<id>.out (fallback /output).
Input bytes are lowercase letters, digits, spaces and newlines; each maximal
run becomes its character followed by its decimal length, a newline run
written as backslash-n plus length. Empty input gives an empty output file.

Three encoders, chosen from a small sample of the input (start, middle and
end), because the cheapest method depends on the average run length:
- almost every run is 1 long: interleave each byte with a placeholder in
  bulk, then fix up the rare longer runs found with bytes.find;
- long runs: find run edges with whole-string operations (a big-integer XOR
  of the data against itself shifted by one byte marks every boundary),
  then emit one piece per run;
- otherwise: a plain loop over the bytes inside a function.
Pieces for run lengths under 64 are precomputed in a table.
"""
import os

# Piece table: TAB[char * 64 + length] for length 1..63, alphabet only.
TAB = [b""] * (128 * 64)
for _c in b"abcdefghijklmnopqrstuvwxyz0123456789 \n":
    _ch = b"\\n" if _c == 10 else bytes([_c])
    TAB[_c * 64 + 1:_c * 64 + 64] = [_ch + str(_n).encode() for _n in range(1, 64)]


def _piece(c, cnt):
    return (b"\\n" if c == 10 else bytes([c])) + str(cnt).encode()


def _plain(d):
    out = []
    ap = out.append
    tab = TAB
    prev = d[0]
    cnt = 1
    for c in d[1:]:
        if c == prev:
            cnt += 1
        else:
            ap(tab[(prev << 6) + cnt] if cnt < 64 else _piece(prev, cnt))
            prev = c
            cnt = 1
    ap(tab[(prev << 6) + cnt] if cnt < 64 else _piece(prev, cnt))
    return b"".join(out)


def _diff(d):
    """diff[i] is nonzero exactly where d[i] != d[i + 1] (run boundary)."""
    n = len(d)
    x = int.from_bytes(d, "little")
    return ((x ^ (x >> 8)) & ((1 << (8 * (n - 1))) - 1)).to_bytes(n - 1, "little")


_TR = bytes(0 if i == 0 else 255 for i in range(256))


def _swar(d):
    # Splitting the boundary map on its nonzero bytes leaves one chunk of
    # zeros per run, of length run_length - 1.
    parts = _diff(d).translate(_TR).split(b"\xff")
    out = []
    ap = out.append
    tab = TAB
    pos = 0
    for p in parts:
        cnt = len(p) + 1
        c = d[pos]
        pos += cnt
        ap(tab[(c << 6) + cnt] if cnt < 64 else _piece(c, cnt))
    return b"".join(out)


def _expand(d):
    # Every run is assumed to be 1 long: byte, placeholder, byte, ...
    # Longer runs are then spliced in; the placeholder becomes "1" and a
    # lone newline byte becomes backslash-n at the end.
    n = len(d)
    exp = bytearray(2 * n)
    exp[0::2] = d
    exp[1::2] = b"\x00" * n
    diff = _diff(d).translate(_TR)
    out = []
    ap = out.append
    tab = TAB
    pos = 0
    find = diff.find
    i = find(0)  # first index where d[i] == d[i + 1]: a run of 2 or more
    while i >= 0:
        j = find(255, i)  # first boundary at or after i; run is d[i:j + 1]
        end = n if j < 0 else j + 1
        if i > pos:
            ap(bytes(exp[2 * pos:2 * i]))
        cnt = end - i
        c = d[i]
        ap(tab[(c << 6) + cnt] if cnt < 64 else _piece(c, cnt))
        pos = end
        i = find(0, end - 1) if end < n else -1
    if pos < n:
        ap(bytes(exp[2 * pos:]))
    return b"".join(out).replace(b"\x00", b"1").replace(b"\n", b"\\n")


def _avg_run(d):
    """Average run length estimated from three 16 KiB samples."""
    n = len(d)
    total = 0
    runs = 0
    for start in (0, n // 2, n - 16384):
        s = d[start:start + 16384]
        diff = _diff(s)
        total += len(s)
        runs += len(diff) - diff.count(0) + 1
    return total / runs


def encode(d):
    n = len(d)
    if n == 0:
        return b""
    if n < 100000:
        return _plain(d)
    avg = _avg_run(d)
    if avg < 1.35:
        return _expand(d)
    if avg > 7:
        return _swar(d)
    return _plain(d)


def main():
    os.umask(0o022)
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    name = os.listdir(in_dir)[0]
    with open(os.path.join(in_dir, name), "rb") as f:
        data = f.read()
    out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
    with open(os.path.join(out_dir, out_name), "wb") as f:
        f.write(encode(data))


if __name__ == "__main__":
    main()
