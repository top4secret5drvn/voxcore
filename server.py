"""VoxCore 0.0.4 Matter."""

from http.server import ThreadingHTTPServer

from core.config import parse_args
from core.network import Handler
from core.world import World


def main():
    args = parse_args()
    world = World(args.world, args.limits, args.demo)
    if args.hz:
        world.sim.dt = 1 / args.hz
    if args.network:
        world.sim.interval = 1 / args.network
    if args.gravity:
        if not all(-100 <= x <= 100 for x in args.gravity):
            raise ValueError("Gravity")
        world.set_gravity(args.gravity)
    world.editors = not args.players
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    server.world = world
    world.sim.thread.start()
    print(f"VoxCore 0.0.4 Matter: http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        world.sim.stop()


if __name__ == "__main__":
    main()
