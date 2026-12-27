"""Drive a fresh Work Spool server through one binary job and shutdown."""
import socket
import sys

from check import frame, read_exact, settle, submit


with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=5) as sock:
    requests = [submit(b"test", b"line\n\x00\xff"), b"C", settle(b"test", 1), b"T", b"F"]
    sock.sendall(b"".join(map(frame, requests)))
    for request in requests:
        size = int.from_bytes(read_exact(sock, 2), "big")
        print(request, read_exact(sock, size))
    if sock.recv(1):
        raise ValueError("unexpected reply after finish")
