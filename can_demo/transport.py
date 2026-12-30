import re
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, Full, Queue

import can
from PySide6.QtCore import QThread, Signal

from .protocol import simulation_frame


def check_socketcan(channel, fd):
    if sys.platform != "linux":
        raise ValueError("SocketCAN requires Linux; use built-in simulation on this computer")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", channel):
        raise ValueError("Invalid CAN interface name")
    interface = Path("/sys/class/net") / channel
    if not interface.exists() or (interface / "type").read_text().strip() != "280":
        raise ValueError(f"CAN interface {channel} not found; enable it in Linux first")
    if not int((interface / "flags").read_text(), 0) & 1:
        raise ValueError(f"{channel} is down; configure the bitrate and bring it up in Linux")
    if fd and int((interface / "mtu").read_text()) < 72:
        raise ValueError(f"CAN FD is not enabled on {channel}; check the Linux link settings")


class BusWorker(QThread):
    ready = Signal()
    issue = Signal(str)

    def __init__(self, simulated, channel, fd, parent=None):
        super().__init__(parent)
        self.simulated = simulated
        self.channel = channel
        self.fd = fd
        self.frames: Queue[can.Message] = Queue(maxsize=4096)
        self.outgoing: Queue[can.Message] = Queue(maxsize=16)
        self.dropped = 0

    def send_frame(self, message):
        try:
            self.outgoing.put_nowait(message)
        except Full:
            return False
        return True

    def _publish(self, message):
        try:
            self.frames.put_nowait(message)
        except Full:
            self.dropped += 1

    def run(self):
        try:
            with ExitStack() as stack:
                peer = None
                if self.simulated:
                    channel = f"can-demo-{id(self)}"
                    bus = stack.enter_context(can.Bus(interface="virtual", channel=channel,
                                                      ignore_config=True))
                    peer = stack.enter_context(can.Bus(interface="virtual", channel=channel,
                                                       ignore_config=True))
                else:
                    check_socketcan(self.channel, self.fd)
                    bus = stack.enter_context(can.Bus(interface="socketcan", channel=self.channel,
                                                      fd=self.fd, receive_own_messages=False,
                                                      ignore_config=True))
                self.ready.emit()
                self._pump(bus, peer)
        except (can.CanError, OSError, ValueError) as exc:
            self.issue.emit(f"Connection interrupted: {exc}")

    def _pump(self, bus, peer):
        counter = 0
        next_sample = time.monotonic()
        while not self.isInterruptionRequested():
            try:
                outgoing = self.outgoing.get_nowait()
            except Empty:
                pass
            else:
                try:
                    bus.send(outgoing, timeout=0.15)
                except (can.CanError, OSError) as exc:
                    self.issue.emit(f"Send failed: {exc}")
                else:
                    outgoing.timestamp = time.time()
                    outgoing.is_rx = False
                    self._publish(outgoing)
            now = time.monotonic()
            if peer is not None:
                peer.recv(timeout=0)
                if now >= next_sample:
                    peer.send(simulation_frame(counter, self.fd), timeout=0)
                    counter += 1
                    next_sample = now + 0.25
            incoming = bus.recv(timeout=0.025)
            if incoming is not None:
                self._publish(incoming)
