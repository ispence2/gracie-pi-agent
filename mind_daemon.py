#!/usr/bin/env python3
"""Gracie's own mind daemon.

Runs the 60-second heartbeat outside the web server, so her life keeps going
when the app restarts or nobody has the phone app open. One shared lock makes
sure only one heartbeat loop runs: her daemon here, or the server's guarded
inline fallback during the first rollout. The daemon waits for the lock and
takes over as soon as the inline fallback lets go (when the app restarts).

Usage:
  python3 mind_daemon.py                 # run forever, 60 s ticks
  python3 mind_daemon.py --once          # one tick and exit (tests and checks)
  python3 mind_daemon.py --interval 60 --initial-delay 8
"""
import argparse
import os
import signal
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

_STOP = False


def _on_signal(_signum, _frame):
    global _STOP
    _STOP = True


def acquire_lock(lock_path=None):
    import autonomy
    return autonomy.acquire_heartbeat_lock(lock_path)


def make_hooks(server):
    """One shared runner for chat and her own wakes: all of her tools, same code path."""
    def run_tool(name, args, settings):
        return server.run_agent_tool(name, args, settings, server.MIND_TOOL_USER_TEXT, autonomous=True)

    def schemas():
        return list(server.AGENT_TOOLS) + [server.SAVE_SKILL_TOOL]

    def text(result, settings):
        return server.tool_text_for_model(result, settings)

    return {"tool_runner_fn": run_tool, "tool_schemas_fn": schemas, "tool_text_fn": text}


def tick_once(server, abilities, autonomy, hooks=None):
    """One heartbeat tick, using the same hands and body sensors as the app."""
    return autonomy.run_heartbeat_tick(
        server.db, server.get_settings, server.get_pi_vitals,
        containers_fn=server.get_containers, api_key_fn=server.turbo_key,
        ntfy_fn=abilities.send_ntfy, version=server.VERSION,
        **(hooks if hooks is not None else make_hooks(server)),
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gracie's own mind daemon (autonomy heartbeat).")
    ap.add_argument("--once", action="store_true", help="run one tick and exit")
    ap.add_argument("--interval", type=int, default=int(os.environ.get("GRACIE_MIND_INTERVAL", "60") or 60))
    ap.add_argument("--initial-delay", type=float, default=float(os.environ.get("GRACIE_MIND_INITIAL_DELAY", "8") or 8))
    ap.add_argument("--lock-file", default=os.environ.get("GRACIE_MIND_LOCK") or None)
    args = ap.parse_args(argv)
    interval = max(1, int(args.interval))

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    lock_fd = None
    if args.once:
        lock_fd = acquire_lock(args.lock_file)
        if lock_fd is None:
            print("[mind] heartbeat lock is busy; another loop is running", flush=True)
            return 3
    else:
        last_wait_log = 0.0
        while lock_fd is None and not _STOP:
            lock_fd = acquire_lock(args.lock_file)
            if lock_fd is None:
                if time.time() - last_wait_log >= 300.0:
                    print("[mind] waiting for heartbeat lock (inline fallback is active)", flush=True)
                    last_wait_log = time.time()
                waited = 0.0
                while waited < 5.0 and not _STOP:
                    time.sleep(0.5)
                    waited += 0.5
    if lock_fd is None:
        return 0

    rc = 0
    body_th = None
    try:
        server, abilities, autonomy = _load_runtime()
        # Make sure the schema exists. Retry briefly if the web server is migrating at the same time.
        last_err = None
        for attempt in range(3):
            try:
                server.init_db()
                last_err = None
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(2)
        if last_err is not None:
            raise last_err
        hooks = make_hooks(server)
        if not args.once:
            try:
                # The live body clock runs every second with zero model calls.
                body_th = autonomy.start_body_clock(server.db, interval_sec=1)
            except Exception:
                body_th = None
        try:
            autonomy.log_autonomy(server.db, "mind_daemon", "STARTED",
                                  f"pid={os.getpid()} interval={interval}s version={server.VERSION}")
        except Exception:
            pass
        if not args.once and args.initial_delay > 0 and not _STOP:
            deadline = time.time() + args.initial_delay
            while not _STOP and time.time() < deadline:
                time.sleep(min(0.5, max(0.0, deadline - time.time())))

        while not _STOP:
            try:
                tick_once(server, abilities, autonomy, hooks)
            except Exception as e:  # noqa: BLE001
                rc = 1
                print("[mind] tick error: %s" % (str(e)[:240]), flush=True)
                try:
                    autonomy.log_autonomy(server.db, "heartbeat", "ERROR", str(e)[:200])
                    import error_log as _el
                    _el.log_error(server.db, "heartbeat", e)
                except Exception:
                    pass
            else:
                rc = 0
            if args.once:
                break
            waited = 0.0
            while not _STOP and waited < interval:
                time.sleep(0.5)
                waited += 0.5
        if not args.once:
            rc = 0
        try:
            autonomy.log_autonomy(server.db, "mind_daemon", "STOPPED", f"pid={os.getpid()}")
        except Exception:
            pass
        return rc
    except Exception as e:  # noqa: BLE001
        print("[mind] fatal: %s" % (str(e)[:240]), flush=True)
        return 1
    finally:
        try:
            if body_th is not None and getattr(body_th, "stop_event", None) is not None:
                body_th.stop_event.set()
        except Exception:
            pass
        try:
            os.close(lock_fd)
        except Exception:
            pass


def _load_runtime():
    import server
    import abilities
    import autonomy
    return server, abilities, autonomy


if __name__ == "__main__":
    sys.exit(main())
