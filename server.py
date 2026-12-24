"""VoxCore 0.0.5 Atmos."""

from http.server import ThreadingHTTPServer

from core.config import parse_args
from core.lab import DemoRoom
from core.network import Handler
from core.world import World


def main():
    args = parse_args()
    fresh = not args.world.exists()
    world = World(None if args.open_lab else args.world, args.limits, args.demo)
    cfg = world.air.config
    if args.air_budget:
        cfg["budget"] = args.air_budget
    if args.air_hz:
        cfg["hz"] = args.air_hz
    if args.boundary:
        cfg["boundary"] = args.boundary
    if args.no_wind:
        cfg["forces"] = False
    if args.no_stress:
        cfg["stress"] = False
    if args.scenario and fresh:
        if args.scenario == "breach":
            world.edit((0, 2, 4), 0, False)
        for d in world.air.devices:
            if (args.scenario == "thermal" and d["kind"] in ("heater", "cooler")) or (
                args.scenario == "pump" and d["kind"] == "pump"
            ):
                d["on"] = True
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
    server.demo = DemoRoom() if world.editors else None
    world.sim.thread.start()
    print(f"VoxCore 0.0.5 Atmos: http://{args.host}:{server.server_port}", flush=True)
    try:
        if args.open_lab:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{server.server_port}/?lab")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if server.demo:
            server.demo.stop()
        world.sim.stop()


if __name__ == "__main__":
    main()
