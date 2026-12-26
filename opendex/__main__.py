"""Explicit entry points. Importing OpenDex does not create an execution environment."""
import argparse
import json
import sys

from .motion import Motion, PLATFORMS, portable_frames
from .protocol import ACTIONS, PROTOCOL, decode


def _stream(runtime):
    from .control import Conflict

    def send(payload):
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        sys.stdout.buffer.write(raw + b"\n")
        sys.stdout.buffer.flush()

    # A separate child process and session per calling client. No image or mic API.
    capabilities = {
        "actions": ["state", *ACTIONS],
        "scenes": ["touch", "desk"], "screenshots": False, "microphone": False,
        "requires_panel_grant": runtime.shared,
    }
    send({"protocol": PROTOCOL, "capabilities": capabilities, "state": runtime.snapshot()})
    while True:
        line = sys.stdin.buffer.readline(4097)
        if not line:
            break
        if len(line) > 4096 or not line.endswith(b"\n"):
            send({"error": "INVALID_SIZE"})
            break
        try:
            data = decode(line)
            if data == {"action": "state"}:
                send({"state": runtime.snapshot()})
            else:
                result = runtime.request("stdio-client", data, agent=True)
                send({"receipt": result, "state": runtime.snapshot()})
        except Conflict as exc:
            send({"error": str(exc)})
        except (ValueError, TypeError, RecursionError, OverflowError):
            send({"error": "INVALID_REQUEST"})


def _shared(runtime, server):
    """The child process owns the panel. Never hand its URL to the planner."""
    import threading
    import webbrowser

    worker = threading.Thread(target=server.serve_forever, name="opendex-panel", daemon=True)
    worker.start()
    try:
        if not webbrowser.open(server.entry):
            raise SystemExit("Could not open the local approval panel")
        _stream(runtime)
    finally:
        server.shutdown()
        worker.join()


def main():
    parser = argparse.ArgumentParser(description="OpenDex · local agent input runtime")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--panel", action="store_true", help="Run the private loopback panel")
    mode.add_argument("--stdio", action="store_true", help="Single-client JSON Lines session")
    mode.add_argument("--shared", action="store_true", help="JSON Lines with an explicit panel grant")
    mode.add_argument("--frames", action="store_true", help="Export a gesture to stdout only")
    parser.add_argument("--open", action="store_true", help="Open panel once in the default browser")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--platform", choices=PLATFORMS, help="App-specific event batches")
    parser.add_argument("--speed", type=float, choices=(.5, 1.), default=1.)
    parser.add_argument("--epoch", type=int, default=1)
    args = parser.parse_args()
    if args.shared and not args.open:
        parser.error("--shared requires --open for the user's approval panel")
    if args.open and (args.stdio or args.frames):
        parser.error("--open only works with the panel")
    if args.frames:
        if not 0 < args.epoch < 2**53:
            parser.error("epoch must be between 1 and 2**53 - 1")
        route = Motion(args.platform).platform_frames if args.platform else portable_frames
        for when, frame in route(args.speed, args.epoch):
            print(json.dumps({"at_ms": when, "frame": frame}, separators=(",", ":")))
        return
    if args.platform or args.epoch != 1 or args.speed != 1.:
        parser.error("gesture options require --frames")
    if not (args.panel or args.stdio or args.open):
        parser.print_help()
        return
    if not 0 <= args.port <= 65535:
        parser.error("port out of range")
    from .runtime import Runtime
    runtime = Runtime(shared=args.shared)
    try:
        if args.stdio:
            _stream(runtime)
            return
        from .server import LocalServer
        with LocalServer(runtime, args.port) as server:
            if args.shared:
                _shared(runtime, server)
                return
            if args.open:
                import webbrowser
                if not webbrowser.open(server.entry):
                    print(server.entry, flush=True)
            else:
                print("Private session — do not share the URL", flush=True)
                print(server.entry, flush=True)
            server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:
        pass
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
