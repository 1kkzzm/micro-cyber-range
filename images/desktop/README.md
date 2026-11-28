# Desktop image (C13, phase 1)

The image runs XFCE on Xvfb as `student` (UID 1000). x11vnc listens on loopback
port 5900. Xvfb uses a local display socket without a TCP listener. The image
requires a readable password file with one line of eight ASCII letters/digits.
Mount the file for the node at `/run/secrets/desktop_vnc_password`. VNC's classic
password check uses at most eight characters. Keep the port on loopback and let
the authenticated application gateway own access. [x11vnc manual](https://manpages.debian.org/bookworm/x11vnc/x11vnc.1.en.html)

From the repo root on Ubuntu:

```bash
bash images/build-all.sh desktop
bash scripts/check_desktop_image.sh
```

The smoke test checks fail-closed startup without credentials, non-root UID,
`network none`, X11/RFB readiness, loopback binding, and shutdown on SIGTERM.
The Desktop image CI workflow runs these checks when the image changes.

On 29/11/2026 the build and smoke test passed on Ubuntu 24.04.5 LTS. A separate
local prototype authenticated guacd 1.5.5 to the test desktop and received a
1024×768 image. The prototype shared the desktop's isolated network namespace
for this protocol check. During the session Docker reported ~106.2 MiB for the
desktop and ~17.79 MiB for guacd. The built image reported 684,596,373 bytes.

The application tunnel, browser tab, credential provisioning and cleanup with
B8 are later phases. The prototype is evidence for desktop/VNC compatibility.
[Guacamole protocol reference](https://guacamole.apache.org/doc/1.5.5/gug/protocol-reference.html)
