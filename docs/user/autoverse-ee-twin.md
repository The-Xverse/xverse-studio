# Autoverse AEB E/E digital twin in Studio (Linux)

The `autoverse-ee-twin` example loads a zonal AEB E/E architecture: front and chassis zonal
ECUs (Zephyr on native_sim), a Vehicle Control HPC (arbiter, fixed fallback supervisor and
radar-only degraded AEB), the S-CORE ADAS/AD HPC, a smart radar model and a legacy brake/ESC
model. Each ECU runs in its own container network namespace and communicates over CAN FD and
Ethernet (SOME/IP with SOME/IP-SD, AUTOSAR E2E, SecOC, VLAN, MACsec, PRP, gPTP and taprio,
functional only, with no timing guarantee). CARLA provides vehicle physics only. This is an
engineering demonstration, not verification evidence.

## Prerequisites

- The Autoverse installation with the twin built and its containers created and stopped
  (`ee_twin/twin_ctl.py create`; see `ee_twin/README.md` in the Autoverse repository).
- CARLA in `../carla-simulator` next to the Autoverse root, `zenohd`, Docker and the component
  Python (`/usr/bin/python3` with `carla`, `zenoh`, `numpy`, `psutil`).
- Ports 2000–2002 and 7447 free; no running twin container; no live router on the plant socket.
- The plant socket directory `/tmp/aebtwin-physics` exists and is yours. It disappears on reboot
  or `/tmp` cleanup; the preflight then reports `AUTOVERSE_TWIN_PLANT_SOCKET_DIR_UNAVAILABLE`.
  Recreate it with `ee_twin/twin_ctl.py create` (Studio never creates it, so that Docker does not
  create the bind source as root).

## Start

    python -I -m xverse_studio.host.launcher --data-dir <dir> --port <port> \
        --static-dir <app>/apps/studio-web/dist --autoverse-ee-twin-root <autoverse root>

Enrollment pins the installation when the launcher starts. After you change any twin file,
binary or container, restart the launcher.

## Drive

Create a project from **Autoverse AEB E/E digital twin**, run the preflight and start the run.
Studio starts the router, CARLA, the VCU, the seven ECU containers in order and the vehicle,
and waits until the Vehicle Control HPC reports its SOME/IP subscriptions. Studio publishes no
driver input. Drive with an external driver connected to `tcp/127.0.0.1:7447`, for example:

    cd <autoverse root>/bridges/carla/examples
    /usr/bin/python3 aeb_demo_driver.py --speed 50 --runs 1

The run page shows the vehicle speed and the Vehicle Control HPC status (configuration,
request source, brake and protected-PDU counters). **Stop** stops every component and container
that the run started.

## Limitations

- Linux only. Source simulation time and deterministic replay are unavailable.
- The protocol functions run on Linux software networking: no timing guarantee and no
  hardware clock discipline (gPTP is uncalibrated without CAP_SYS_TIME).
- The demonstration keys used by MACsec and SecOC are test material from the twin's
  configuration, not managed key material.
- The ECU containers run with `NET_ADMIN` and `/dev/net/tun` in the hub's PID namespace, and the
  ADAS/AD HPC with `seccomp=unconfined` (S-CORE middleware). Enrollment refuses any container
  configured more widely.
