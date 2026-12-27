"""Run three real requests against the bundled read-only sample."""
import argparse
from check import HERE, WORK, emit, server, connect, request, response


def demo(engine):
    WORK.mkdir(exist_ok=True, parents=True)
    ir = emit(HERE)
    with server(ir, engine, HERE / "fixture") as port:
        with connect(port) as client, client.makefile("rb") as stream:
            client.sendall(request("/runs?project=core&limit=1") +
                           request("/runs/latest") +
                           request("/compare", "POST", True, b"left=r7&right=r8"))
            for _ in range(3):
                status, _, body = response(stream)
                assert status == b"HTTP/1.1 200 OK\r\n"
                print(body.decode())
            assert stream.read(1) == b""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    demo(parser.parse_args().engine)
