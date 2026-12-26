import argparse
import webbrowser

from .runtime import Runtime
from .server import LocalServer


def main():
    parser = argparse.ArgumentParser(description="OpenDex local browser lab")
    parser.add_argument("--port", type=int, default=7845, help="0 selects a free port")
    parser.add_argument("--open", action="store_true", help="Open the control panel once")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Port out of range")
    runtime = Runtime()
    try:
        try:
            server = LocalServer(runtime, args.port)
        except OSError as exc:
            parser.error(f"Cannot listen on port {args.port}: {exc}. Try --port 0")
        with server:
            print(f"OpenDex  {server.origin}/   (Ctrl+C to quit)", flush=True)
            if args.open:
                webbrowser.open(server.origin + "/")
            try:
                server.serve_forever(poll_interval=.25)
            except KeyboardInterrupt:
                pass
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
