"""Emit the hub's machine records for a short two-session script."""
import argparse
import json
import struct

from check import HERE, TARGET, compile_ir, exit_packet, fixtures, program, snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--workspace', action='store_true')
    args = parser.parse_args()
    TARGET.mkdir(exist_ok=True)
    frames = fixtures()
    commands = [
        ('replay build',), ('replay test',),
        ('join ci build',), ('join ci test',),
        ('mark ci',), ('watch ci all text', '界X'.encode()),
        ('feed build', snapshot(17, frames[1])),
        ('focus build',), ('send', b'X'), ('detach build',),
        ('focus test',), ('feed test', snapshot(8, frames[2])),
        ('replay build',), ('back',), ('flush',),
        ('find ci', '界X'.encode()), ('excerpt 0',),
        ('feed build', exit_packet(0)), ('feed test', exit_packet(7)),
        ('changes ci',), ('collect ci',),
    ]
    if args.workspace:
        commands.extend([
            ('cast 24 80', struct.pack('<II', 13, 3) + b'ok\n'),
            ('register alpha peer4',), ('replay alpha',),
            ('follow log alpha 6 0',),
            ('feed alpha', snapshot(5, frames[1])),
            ('feed alpha', snapshot(6, frames[2])),
            ('pull log',), ('pull log',), ('confirm log 1 2',), ('position log',), ('range alpha 1 2',),
            ('member alpha',), ('freeze log 1',), ('resume log 1 2',), ('ackbytes log', struct.pack('<QQQ', 5, 1, 2)),
            ('resume log 1 7',), ('atbyte log',),
            ('close alpha',), ('retire alpha',),
            ('register beta peer4',), ('replay beta',), ('bytes beta 5 2 7',), ('close beta',),
        ])
    ir = compile_ir(HERE/'main.vva', 'hub')
    with program(args.engine, ir) as (client, _):
        for command in commands:
            for item in client.run(*command):
                if isinstance(item, tuple):
                    header, payload = item
                    print(json.dumps(dict(record=header, hex=payload.hex())))
                else:
                    print(json.dumps(dict(record=item)))
                if item == 'reject' or (isinstance(item, str) and item.startswith('syntax ')):
                    raise ValueError(command[0])


if __name__ == '__main__':
    main()
