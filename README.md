

https://github.com/user-attachments/assets/c8c0c6ee-b241-4dee-a047-f1c5c870b169

# demo-can-bus-analyzer

[English](README.md) | [简体中文](README_zh.md)

[![Quectel Pi](https://img.shields.io/badge/Platform-Quectel%20Pi-blue)](https://github.com/Quectel-Pi/)

CAN Analysis Console is a graphical tool for Classical CAN and CAN FD on the Quectel Pi M2. Use it to receive, send, and filter frames, decode and plot signals, and record CSV logs. With an HDMI display and an external CAN transceiver, you can test with a sensor, another CAN node, or a USB-CAN adapter. Use the built-in simulation to preview the console without a bus connection.

![CAN Analysis Console receiving CAN FD frames on the Quectel Pi M2](assets/can-bus-fd-live.png)

**Demo video:** [Watch the M2 demonstration (MP4)](assets/demo-can-bus-analyzer.mp4)

---

## Features

- Work with Classical CAN and CAN FD, 11-bit standard IDs, and 29-bit extended IDs. Set bitrates, send hexadecimal payloads, and select BRS for FD frames.
- Switch between the per-ID summary and live trace. Filter by CAN ID and direction, and inspect frame counts, estimated rates, and payload changes.
- View raw frames or Classical SAE J1939 headers, import a DBC, or define signals manually. The console does not auto-detect proprietary protocols.
- Plot numeric signals live, record or export CSV files, and open CSV logs created by the console for offline inspection.
- Use built-in simulation, switch between Chinese and English, and run in full screen.

---

## Hardware

| Hardware | Quantity | Notes |
| --- | ---: | --- |
| Quectel Pi M2 and power supply | 1 each | Use the Debian 13 desktop image |
| HDMI display, HDMI cable, keyboard and mouse | 1 set | For local operation |
| External CAN transceiver | 1 | TXD/RXD on the M2 side must be 3.3 V compatible; use a CAN FD-rated transceiver for FD tests |
| Logic-level shifter | As needed | Use only if the transceiver logic is incompatible with the M2's 3.3 V interface; it must support the configured rate |
| CAN sensor or USB-CAN adapter with a computer | 1 peer | Required only for the physical bus; both nodes must support FD for FD testing |
| Jumpers, twisted pair, and termination | As needed | Use 120 Ω at each physical end; do not duplicate built-in termination |

**Wiring:** With power off, connect physical pin 16 (CAN0_TX) to transceiver TXD, pin 18 (CAN0_RX) to RXD, and pin 9 to GND. Connect CANH to the peer's CANH and CANL to CANL; never connect the bus pair directly to the M2 header. See the [wiring guide](docs/接线说明.md#can-wiring-guide) for power, logic levels, and termination.

![External CAN bus wiring for the Quectel Pi M2](assets/can-bus-wiring.svg)

---

## Quick Start

Use the Quectel Pi M2 ARM64 Debian 13 desktop image. The demo was verified on the board with Python 3.13. The first installation needs a network connection; installing missing system packages requires `sudo`. The installer creates or reuses the project-local `.venv` and installs the dependencies in `requirements.txt`.

Run these commands as your regular user in a terminal on the M2 desktop:

```bash
mkdir -p ~/projects
git clone https://github.com/weltonjiang/demo-can-bus-analyzer.git ~/projects/demo-can-bus-analyzer
cd ~/projects/demo-can-bus-analyzer
bash install.sh
bash run_start.sh
```

If Git is unavailable, select **Code → Download ZIP** in the [GitHub repository](https://github.com/weltonjiang/demo-can-bus-analyzer), extract the source into `~/projects/demo-can-bus-analyzer/`, and continue from the `cd` step.

**Expected result**

The installer prints `Install complete.` and registers **CAN Analysis Console** (**CAN分析控制台** on a Chinese desktop) in the applications menu. Without hardware, run `bash run_start.sh --simulate --fd` to see standard ID `0x322` with a changing 12-byte payload. Use `bash run_start.sh --fullscreen` for full screen and press Esc to leave it.

**Usage**

Before connecting to an external bus, run `ip -br link show can0`. If the interface is missing, run `sudo qpi-config can0 enable` and reboot. Open the console, select **External CAN bus**, and use **Show CAN Settings → Apply CAN settings…** to match the peer's frame mode and bitrates. Authorize the changes and click **Connect**. Example bench rates are 500 kbit/s for Classical CAN, or 500 kbit/s arbitration and 2 Mbit/s data for CAN FD. Use the rates specified by your device. `CAN traffic detected` confirms reception, not device identification.

- **Receive and filter:** Use **By ID** for statistics and **Live Trace** for individual frames. Type an ID prefix and select a full ID from the suggestions. Filter by **RX** or **TX** as needed.
- **Transmit:** On an isolated bench, enter the hexadecimal ID and payload under **Send frame**, select **Extended**, **FD**, and **BRS** as needed, and click **Send**. Confirm reception on the peer.
- **Inspect protocols and decode signals:** Use **Raw CAN** if the protocol is unknown, or **SAE J1939** to view known Classical J1939 headers. Use **Import DBC…** for a DBC or **Manual Setup…** for a vendor's field layout. The included `bench.dbc` decodes `Position` and `Sequence` from the 8-byte Classical CAN standard frame `0x530`.
- **Inspect and plot:** Double-click a frame in **Live Trace** and choose a raw byte or decoded signal under **Plot signal**. Plot existing matches and enable **Follow this CAN ID** to keep adding new ones.
- **CSV:** Use **Record…** to capture continuously or **Export CSV…** to save filtered frames. Disconnect and use **Open CSV…** to view a CSV created by the console.

**Developer documentation**

- [CAN wiring guide](docs/接线说明.md#can-wiring-guide)
- [Quectel Pi platform resources](https://github.com/Quectel-Pi/)

---

## Project Layout

```text
demo-can-bus-analyzer/
├── assets/            # Screenshots, wiring diagram, and demo video
├── can_demo/          # PySide6 UI, SocketCAN I/O, decoding, and CSV
├── docs/              # CAN wiring guide
├── bench.dbc          # Example signal definitions for 0x530
├── requirements.txt  # Python dependencies
├── install.sh         # Installer and application menu registration
├── run_start.sh       # Desktop launcher
├── README.md          # English README
└── README_zh.md       # Chinese README
```

---

## Reporting Issues

Ask for help in the [Quectel Pi forum](https://forumschinese.quectel.com/c/quectel-pi/58) or report a problem in [GitHub Issues](https://github.com/weltonjiang/demo-can-bus-analyzer/issues). Include your OS version, transceiver model, CAN mode and bitrates at both ends, and the output of `ip -details link show can0`. Pull requests are welcome.
