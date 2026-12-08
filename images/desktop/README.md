# Desktop image (C13, phase 1)

The image runs XFCE as `student` (UID 1000) with TigerVNC as the X server.
Its RFB listener uses loopback port 5900 and its X display uses a local socket.
The image requires a readable password file with one line of eight ASCII letters/digits.
Mount the file for the node at `/run/secrets/desktop_vnc_password`. VNC's classic
password check uses at most eight characters. Keep the port on loopback and let
the authenticated application gateway own access. [Xtigervnc manual](https://manpages.debian.org/bookworm/tigervnc-standalone-server/Xtigervnc.1.en.html)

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

## Managed lab

On the Linux bridge driver, build the desktop image, configure a dedicated
random `CR_DESKTOP_VNC_SECRET` of at least 32 characters in the deployment
environment, and start Compose with the `gui` profile. Provision the
`topologies/examples/managed-desktop.yaml` scenario through the normal
scenario assignment and lab API. The worker writes a per-container
credential before launch, and the gateway derives the same value from the
committed runtime identity. The managed image drops the desktop process to
UID 1000 and the VNC listener to UID 1001. The password file has mode
`0400` and belongs to UID 1001. TigerVNC's password file is generated in a
private directory owned by the same UID and removed when the desktop stops.
The unprivileged relay only connects to the
fixed loopback listener through the existing Docker exec ACL.

Keep the secret unchanged while managed desktops are active. To disable
GUI, destroy those labs, remove the secret from the API/worker environment,
and stop `guacd`. The shell and routing lab paths keep the same policy.
