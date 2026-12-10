import argparse
import sys

from methodgraph_worker import __version__
from methodgraph_worker.protocol import Worker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="methodgraph_worker", description="Speaks the JSON Lines worker protocol on stdin/stdout."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args(argv)

    # stdout carries protocol messages only: anything else that prints (libraries, stray
    # debug output) goes to stderr, which Rust stores in logs/worker.log.
    protocol_out = sys.stdout
    sys.stdout = sys.stderr
    Worker(protocol_out).run(sys.stdin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
