# Tercaso FH FPV client

This is a native-free Python implementation of the FH camera path used by the
Tercaso Fly app. It logs into the FH service, opens a real-time video preview,
parses the FH stream frames, and sends the encoded H.264 data to `ffplay` or a
browser.

## Requirements
- Python 3.6+ (on Windows, replace the `python3` command with `python` because the interpreter is named `python.exe` instead of `python3.exe`)
- FFmpeg
- Pip packages: `python3 -m pip install -r requirements.txt`

## Run

Connect your computer to the drone's Wi-Fi, then:

```sh
python3 fh_main.py
```

To watch in a browser, run:

```sh
python3 fh_main.py --browser
```

Open `http://localhost:8090/`. The browser mode uses FFmpeg to convert the
H.264 stream into MJPEG for the page. Use `--http-host 0.0.0.0` if the browser
runs on another device on your local network.

To save the encoded stream rather than display it:

```sh
python3 fh_main.py --drone-ip 172.19.10.1 --output capture.h264
```

The CLI accepts `--port`, `--username`, `--password`, `--aes-key`, `--enc-id`,
`--device-type`, `--ffplay`, `--ffmpeg`, `--http-host`, and `--http-port`.
Defaults mirror the app configuration: service port 8866, encoder ID 2, FH
type 9 (Dev83, the current drone's reported type), and the app's default
login/key (`guanxukj@fh8620.`). Use `--device-type 8` to select the Dev62
handler. Both known handlers use the same 44-byte video frame format; type 8
uses command opcode 8 and type 9 uses opcode 9. Ctrl-C closes the preview and
login sockets. The client reconnects indefinitely after a disconnect or 15
seconds without video; set `--reconnect-delay` and `--stream-timeout` to change
those intervals.

## Modules

- `fh_crypto.py` implements the SDK's `IT` AES-ECB TCP envelope.
- `fh_protocol.py` constructs and parses FH command packets and handles login,
  preview start, and preview stop.
- `fh_stream.py` extracts encoded frames from the FH Dev62 44-byte frame
  headers on the raw TCP stream.
- `fh_sdk.py` composes the protocol and stream parser into a small session API.
- `fh_browser.py` decodes the H.264 stream through FFmpeg and serves an MJPEG
  page over HTTP.
- `fh_main.py` provides the command-line viewer/capture tool.

The packet layout and stream parser were derived by decompiling
`libFHDEV_Net.so` and `libFHExtraJni.so` with Ghidra. The previous ctypes/native
SDK dependency has been removed. This is an initial protocol port and still
needs a live FH drone session to validate the inferred command fields and
firmware-specific variations; if the login or preview command is rejected,
capture the app's traffic for that firmware and compare it with the packet
builder in `fh_protocol.py`.

## AI Notice
This project was largely reverse-engineered using Codex, from the Tercaso Fly SDK. The SDK
used plenty of obfusication and such, so it was far too complicated for one person to decompile
alone and rewrite a implementation of.

## License
This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
