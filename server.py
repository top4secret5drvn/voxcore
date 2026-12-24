"""VoxCore 0.0.3 Space."""

from http.server import ThreadingHTTPServer

from core.config import parse_args
from core.network import Handler
from core.world import World


def main():
    args = parse_args()
    world = World(args.world, args.limits, args.demo)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    server.world = world
    print(f"VoxCore 0.0.3 Space: http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
