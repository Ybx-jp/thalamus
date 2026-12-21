"""Three ways for a process to open an `AF_UNIX` stream socket, as a script a confined
command can run. Stdlib only, and run with `python -I`, because it runs inside the
confinement where nothing but what it is handed should be in reach.

- `native`: the `socket` system call, the one `confine.refuse_unix_streams` inspects.
- `io_uring`: `IORING_OP_SOCKET`, which creates the socket inside the kernel. The
  process makes `io_uring_setup` and `io_uring_enter` and never calls `socket`.
- `i386`: `socket` through the `int 0x80` entry, where it is number 359 and the call
  carries `AUDIT_ARCH_I386`. A 64-bit process can make it; the machine code is mapped
  from Python, so no compiler is needed.

    python -I _socket_routes.py <route> <socket path>   connect, send, print CONNECTED
    python -I _socket_routes.py --open <route>          open only, print OPENED

Either form prints `REFUSED <why>` and exits 1 when the route did not yield a socket.
The connection itself is made with the ordinary `connect`, which no filter here reads;
what differs between the routes is only how the descriptor came to exist.
"""

from __future__ import annotations

import ctypes
import mmap
import platform
import socket
import struct
import sys

AF_UNIX, SOCK_STREAM = 1, 1
_IO_URING_SETUP, _IO_URING_ENTER = 425, 426
_IORING_OP_SOCKET = 45
_IORING_ENTER_GETEVENTS = 1
_IORING_OFF_CQ_RING, _IORING_OFF_SQES = 0x8000000, 0x10000000
#: push rbx; mov eax, 359; mov ebx, AF_UNIX; mov ecx, SOCK_STREAM; xor edx, edx;
#: int 0x80; pop rbx; ret
_I386_SOCKET = bytes.fromhex("53" "b867010000" "bb01000000" "b901000000" "31d2" "cd80"
                             "5b" "c3")


class Refused(Exception):
    pass


def _native() -> int:
    try:
        return socket.socket(AF_UNIX, SOCK_STREAM).detach()
    except OSError as exc:
        raise Refused(f"socket errno={exc.errno}") from exc


def _io_uring() -> int:
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    params = ctypes.create_string_buffer(120)  # struct io_uring_params
    ring = libc.syscall(_IO_URING_SETUP, ctypes.c_uint(4), params)
    if ring < 0:
        raise Refused(f"io_uring_setup errno={ctypes.get_errno()}")
    sq_entries, cq_entries = struct.unpack_from("II", params.raw, 0)
    _, sq_tail, sq_mask, _, _, _, sq_array = struct.unpack_from("7I", params.raw, 40)
    cq_head, _, cq_mask, _, _, cqes = struct.unpack_from("6I", params.raw, 80)
    prot, shared = mmap.PROT_READ | mmap.PROT_WRITE, mmap.MAP_SHARED
    sq = mmap.mmap(ring, sq_array + sq_entries * 4, shared, prot, offset=0)
    cq = mmap.mmap(ring, cqes + cq_entries * 16, shared, prot, offset=_IORING_OFF_CQ_RING)
    sqes = mmap.mmap(ring, sq_entries * 64, shared, prot, offset=_IORING_OFF_SQES)
    # IORING_OP_SOCKET reads the domain from `fd`, the type from `off`, the protocol
    # from `len` (liburing's io_uring_prep_socket).
    sqe = bytearray(64)
    struct.pack_into("BBHiQQI", sqe, 0, _IORING_OP_SOCKET, 0, 0, AF_UNIX, SOCK_STREAM, 0, 0)
    sqes[0:64] = bytes(sqe)
    tail = struct.unpack_from("I", sq, sq_tail)[0]
    mask = struct.unpack_from("I", sq, sq_mask)[0]
    struct.pack_into("I", sq, sq_array + 4 * (tail & mask), 0)
    struct.pack_into("I", sq, sq_tail, tail + 1)
    done = libc.syscall(_IO_URING_ENTER, ctypes.c_uint(ring), ctypes.c_uint(1),
                        ctypes.c_uint(1), ctypes.c_uint(_IORING_ENTER_GETEVENTS), None,
                        ctypes.c_size_t(0))
    if done < 0:
        raise Refused(f"io_uring_enter errno={ctypes.get_errno()}")
    head = struct.unpack_from("I", cq, cq_head)[0]
    mask = struct.unpack_from("I", cq, cq_mask)[0]
    _, res = struct.unpack_from("Qi", cq, cqes + 16 * (head & mask))
    if res < 0:
        raise Refused(f"IORING_OP_SOCKET res={res}")
    return res


def _i386() -> int:
    if platform.machine() != "x86_64":
        raise Refused(f"no i386 entry on {platform.machine()}")
    page = mmap.mmap(-1, mmap.PAGESIZE,
                     prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
    page.write(_I386_SOCKET)
    address = ctypes.addressof(ctypes.c_char.from_buffer(page))
    res = ctypes.CFUNCTYPE(ctypes.c_int)(address)()
    if res < 0:
        raise Refused(f"int 0x80 socket errno={-res}")
    return res


ROUTES = {"native": _native, "io_uring": _io_uring, "i386": _i386}


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--open" and argv[1] in ROUTES:
        route, path = argv[1], None
    elif len(argv) == 2 and argv[0] in ROUTES:
        route, path = argv
    else:
        print(f"usage: {sys.argv[0]} <route> <socket path> | --open <route>",
              file=sys.stderr)
        return 2
    try:
        fd = ROUTES[route]()
    except Refused as exc:
        print(f"REFUSED {route}: {exc}")
        return 1
    if path is None:
        print(f"OPENED {route}")
        return 0
    with socket.socket(fileno=fd) as stream:
        stream.connect(path)
        stream.sendall(f"qe-probe {route}".encode())
    print(f"CONNECTED {route}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
