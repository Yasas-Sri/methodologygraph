import argparse
import os
import sys

from methodgraph_worker import __version__
from methodgraph_worker.handlers import HANDLERS
from methodgraph_worker.protocol import Handler, Worker
from methodgraph_worker.protocol.testing import ENV_VAR, TEST_HANDLERS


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
    handlers: dict[str, Handler] = dict(HANDLERS)
    if os.environ.get(ENV_VAR) == "1":
        handlers.update(TEST_HANDLERS)
    Worker(protocol_out, handlers).run(sys.stdin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
