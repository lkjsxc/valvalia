"""Input records for avt/screen.vva at 544c1a11d."""
import sys

sys.stdout.buffer.write(
    b"a\x1b[31mb\x1b[0mc[.]" + "界".encode() + b"\xff"
    b"XYZ\xff"
    b"6x3\xfc"
    b"\x1b[?1049h\x1b[H\x1b[38;2;7;8;9mALT\xff"
    b"\x1b[?1049l\xff"
    b"\r\nold\r\n111\r\n222\r\n333\r\n444\r\n555\r\n666\r\n777\xff"
)
