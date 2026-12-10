#!/usr/bin/env python3
"""Decompress vendor-lzop streams (lzop header + lzo1x blocks, no padding)."""
import ctypes, struct, sys

LZO = ctypes.CDLL("liblzo2.so.2")
LZO.lzo1x_decompress_safe.argtypes = [ctypes.c_char_p, ctypes.c_uint,
                                      ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint),
                                      ctypes.c_void_p]
LZO.lzo1x_decompress_safe.restype = ctypes.c_int
E_OK = 0
E_INPUT_OVERRUN = -4
E_INPUT_NOT_CONSUMED = -8

def decompress_block(comp, usize, verbose=False):
    """Return (decompressed_bytes, consumed_input_len) for one lzo1x block."""
    lo, hi = 4, len(comp)
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        olen = ctypes.c_uint(usize)
        out = ctypes.create_string_buffer(usize)
        rc = LZO.lzo1x_decompress_safe(comp, mid, out, ctypes.byref(olen), None)
        if rc == E_OK:
            best = (mid, out.raw[:usize])
            hi = mid - 1
        elif rc == E_INPUT_NOT_CONSUMED:
            hi = mid - 1
        elif rc == E_INPUT_OVERRUN:
            lo = mid + 1
        else:
            if verbose:
                print(f'  lzo rc={rc} at in_len={mid} (usize={usize})', file=sys.stderr)
            lo = mid + 1
    if best is None:
        raise RuntimeError(f'lzo block failed (usize={usize})')
    return best[1], best[0]

def decompress_stream(data, start, verbose=False, max_blocks=100000):
    off = start
    if data[off:off+5] == b'\x89LZO\x00':
        off += 9
    elif data[off:off+4] == b'\x0d\x0a\x1a\x0a':
        off += 4
    else:
        raise RuntimeError(f'bad magic at {start:#x}')
    version = struct.unpack('>H', data[off:off+2])[0]
    off += 2 + 2 + 2          # version, lib, needed
    method, level = data[off], data[off+1]
    off += 2
    flags = struct.unpack('<I', data[off:off+4])[0]
    off += 4 + 4 + 4 + 4      # flags, mode, mtime, gmtdiff
    namelen = data[off]; off += 1
    name = data[off:off+namelen].decode('latin1', 'replace'); off += namelen
    # vendor adds a 4-byte field after the name; then blocks start.
    block_off = off + 4
    v = struct.unpack('>I', data[block_off:block_off+4])[0]
    if not (0x1000 < v < 0x1000000):
        raise RuntimeError(f'bad first block size {v:#x} at {block_off:#x}')
    if verbose:
        print(f'lzop ver={version:#x} method={method} level={level} '
              f'flags={flags:#x} name={name!r} blocks@{block_off:#x}')
    has_D = bool(flags & 1)
    has_C = bool(flags & 2)
    out = bytearray()
    off = block_off
    n = 0
    while True:
        usize = struct.unpack('>I', data[off:off+4])[0]
        off += 4
        if usize == 0:
            break
        if has_D: off += 4
        if has_C: off += 4
        comp = data[off:off + 4*1024*1024]
        res, consumed = decompress_block(bytes(comp), usize, verbose)
        out += res
        off += consumed
        n += 1
        if n > max_blocks:
            raise RuntimeError('too many blocks')
        if verbose and n % 50 == 0:
            print(f'  block {n}: usize={usize:#x} consumed={consumed:#x} off={off:#x} out={len(out):#x}')
    return bytes(out)

if __name__ == '__main__':
    src, start, dst = sys.argv[1], int(sys.argv[2], 16), sys.argv[3]
    data = open(src, 'rb').read()
    res = decompress_stream(data, start, verbose=True)
    open(dst, 'wb').write(res)
    print(f'wrote {len(res)} bytes to {dst}')
