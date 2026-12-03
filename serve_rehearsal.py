import argparse
from pathlib import Path

from sessions.http import RehearsalHandler, create_server


class ReadyHandler(RehearsalHandler):
    def _get(self, path, parameters):
        if path == "/health":
            return {"state": "ready"}
        return super()._get(path, parameters)


def main():
    parser = argparse.ArgumentParser(description="Start the rehearsal API with a readiness check")
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--host", choices=("127.0.0.1",), required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--policy", choices=("first_arrival", "b_priority"), default=None,
                        help="classroom-wide shared-cue policy (defaults to SHARED_CUE_POLICY or first_arrival)")
    options = parser.parse_args()
    with create_server(options.db, options.port, policy=options.policy) as server:
        server.RequestHandlerClass = ReadyHandler
        print(f"http://{options.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
