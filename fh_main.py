#!/usr/bin/env python3
#!/usr/bin/env python3
"""View or capture FPV video from the Tercaso FH family over Wi-Fi."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from fh_browser import MjpegOutput
from fh_sdk import FhClient


DEFAULT_IP = "172.19.10.1"
DEFAULT_PORT = 8866
DEFAULT_USER = "guanxukeji"
DEFAULT_PASSWORD = "gxrdw60"
DEFAULT_AES_KEY = "guanxukj@fh8620."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drone-ip", default=DEFAULT_IP, help="FH drone address (default: %(default)s)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="FH SDK TCP port")
    parser.add_argument("--username", default=DEFAULT_USER)
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--aes-key", default=DEFAULT_AES_KEY)
    parser.add_argument("--enc-id", type=int, choices=(1, 2), default=2,
                        help="video encoder ID (app default: 2)")
    parser.add_argument("--device-type", type=int, choices=(8, 9), default=9,
                        help="FH handler type: 8=Dev62, 9=Dev83 (default: current type 9)")
    parser.add_argument("--ffplay", default="ffplay", help="ffplay executable name or path")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="ffmpeg executable for browser mode")
    parser.add_argument("--browser", action="store_true",
                        help="serve browser video at http://127.0.0.1:8090/")
    parser.add_argument("--http-host", default="127.0.0.1", help="browser server bind address")
    parser.add_argument("--http-port", type=int, default=8090, help="browser server port")
    parser.add_argument("--output", type=Path, help="save encoded H.264 bytes instead of displaying")
    parser.add_argument("--reconnect-delay", type=float, default=2.0,
                        help="seconds between reconnect attempts (default: %(default)s)")
    parser.add_argument("--stream-timeout", type=float, default=15.0,
                        help="reconnect after this many idle seconds (default: %(default)s)")
    parser.add_argument("--version", action="version", version="Tercaso FH FPV client 0.3.0")
    args = parser.parse_args()

    if args.browser and args.output:
        parser.error("--browser and --output cannot be used together")

    player = None
    output = None
    browser = None
    if args.browser:
        try:
            browser = MjpegOutput(args.ffmpeg, args.http_host, args.http_port)
        except (OSError, RuntimeError) as exc:
            print(f"Cannot start browser stream: {exc}", file=sys.stderr)
            return 2
    elif args.output:
        try:
            output = args.output.open("wb")
        except OSError as exc:
            print(f"Cannot open {args.output}: {exc}", file=sys.stderr)
            return 2
    else:
        ffplay = shutil.which(args.ffplay)
        if not ffplay:
            print("ffplay is required for display. Install FFmpeg or use --output capture.h264.",
                  file=sys.stderr)
            return 2
        player = subprocess.Popen(
            [ffplay, "-hide_banner", "-loglevel", "warning", "-fflags", "nobuffer",
             "-flags", "low_delay", "-framedrop", "-f", "h264", "-i", "pipe:0"],
            stdin=subprocess.PIPE,
        )

    count = 0
    try:
        while True:
            client = FhClient(args.drone_ip, args.port, args.username, args.password,
                              args.aes_key, encoder_id=args.enc_id,
                              device_type=args.device_type,
                              idle_timeout=args.stream_timeout)
            try:
                print(f"Connecting to FH drone {args.drone_ip}:{args.port} ...", flush=True)
                client.start()
                if browser:
                    print(f"FPV stream active at {browser.url} Press Ctrl-C to stop.", flush=True)
                else:
                    print("FPV stream active. Press Ctrl-C to stop.", flush=True)
                reported = client.control.reported_device_type
                if reported is not None and reported != args.device_type:
                    print(f"Drone reported FH type {reported}; using selected handler type {args.device_type}.",
                          file=sys.stderr, flush=True)
                for frame in client.frames():
                    if output:
                        output.write(frame)
                        output.flush()
                    elif browser:
                        browser.write_h264(frame)
                    elif player and player.stdin:
                        player.stdin.write(frame)
                        player.stdin.flush()
                        if player.poll() is not None:
                            raise RuntimeError("ffplay exited while the stream was active")
                    count += 1
                    if count == 1 or count % 300 == 0:
                        print(f"Received {count} frames", flush=True)
                print("FH stream closed; reconnecting.", file=sys.stderr, flush=True)
            except KeyboardInterrupt:
                break
            except (ConnectionError, OSError, RuntimeError, ValueError) as exc:
                print(f"FH connection stopped: {exc}", file=sys.stderr, flush=True)
            finally:
                client.close()
            print(f"Retrying in {args.reconnect_delay:g}s ...", flush=True)
            time.sleep(max(0.0, args.reconnect_delay))
    except KeyboardInterrupt:
        pass
    finally:
        if browser:
            browser.close()
        if output:
            output.close()
        if player:
            if player.stdin:
                try:
                    player.stdin.close()
                except OSError:
                    pass
            try:
                player.wait(timeout=2)
            except subprocess.TimeoutExpired:
                player.terminate()
    print(f"Stopped after {count} frames.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
