"""Run one service: python -m askora auth [--reload]

Listener precedence is ADDR, then PORT, then the service's default port."""

import argparse
import asyncio
import os
import sys

import uvicorn

PORTS = {"gateway": 8080, "auth": 8081, "chat": 8082, "billing": 8083}


def listen_address(service: str) -> tuple[str, int]:
    if addr := os.environ.get("ADDR"):
        host, _, port = addr.rpartition(":")
        return host or "0.0.0.0", int(port)
    return os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT") or PORTS[service])


def main() -> None:
    parser = argparse.ArgumentParser(prog="askora", description=__doc__)
    parser.add_argument("service", choices=PORTS)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    host, port = listen_address(args.service)
    target = f"askora.{args.service}.main:app"
    options = {
        "host": host,
        "port": port,
        "access_log": False,
        "server_header": False,
        "timeout_keep_alive": 120,
        "timeout_graceful_shutdown": 20,
    }
    if sys.platform != "win32" or args.reload:
        uvicorn.run(target, reload=args.reload, **options)
        return
    # psycopg's async driver cannot use the default Windows event loop.
    server = uvicorn.Server(uvicorn.Config(target, **options))
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    main()
