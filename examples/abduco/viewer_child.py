"""A PTY child that waits for input between fragments, including during detach."""
import os
import sys
import termios


def respond(command, data):
    assert sys.stdin.readline() == command + '\n'
    os.write(1, data)


os.write(1, b'one\ntwo\nthree\nfour\nfive\nabcdef\x1b[31')
respond('away', b';1mR\x1b[4')
respond('underline', b'mU\xf0\x9f')
respond('next', b'\x99')
respond('finish', b'\x82Z\x1b[0m')
assert sys.stdin.readline() == 'size\n'
rows, cols = termios.tcgetwinsize(0)
os.write(1, f'{rows}x{cols}'.encode())
respond('exit', b'\xff!\xe2\x82')
sys.exit(37)
