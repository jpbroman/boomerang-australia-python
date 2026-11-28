"""TCP server/client with the C++-compatible length-prefixed text protocol."""

import socket
import sys
from typing import List, Optional, Tuple

from game import Answer, Exchange, number, play
from rng import Mt19937

PORT = 2048
MAX_FRAME = 65536


class Socket:
    """A buffered channel carrying ``type + length + '\\n' + payload`` frames."""

    def __init__(self, connection: socket.socket):
        self.connection = connection
        self.reader = connection.makefile("rb")

    def send_frame(self, kind: str, payload: str) -> bool:
        data = payload.encode("utf-8")
        if len(data) > MAX_FRAME:
            return False
        header = f"{kind}{len(data)}\n".encode("ascii")
        try:
            self.connection.sendall(header + data)
            return True
        except OSError:
            return False

    def receive_frame(self) -> Optional[Tuple[str, str]]:
        try:
            line = self.reader.readline()
        except OSError:
            return None
        if not line or not line.endswith(b"\n"):
            return None
        header = line[:-1].decode("ascii", errors="replace")
        if len(header) < 2 or len(header) > 7:
            return None
        kind = header[0]
        size = number(header[1:])
        if size < 0 or size > MAX_FRAME:
            return None
        payload = self._read_exact(size)
        if payload is None:
            return None
        return kind, payload.decode("utf-8", errors="replace")

    def _read_exact(self, size: int) -> Optional[bytes]:
        chunks = []
        remaining = size
        while remaining:
            try:
                chunk = self.reader.read(remaining)
            except OSError:
                return None
            if not chunk:
                return None
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def close(self) -> None:
        try:
            self.reader.close()
        except OSError:
            pass
        try:
            self.connection.close()
        except OSError:
            pass


class ClientExchange:
    """Bridges the game engine to one connected client."""

    def __init__(self, channel: Socket):
        self.channel = channel

    def send(self, message: str, answer: Optional[Answer]) -> bool:
        kind = "Q" if answer is not None else "M"
        if not self.channel.send_frame(kind, message):
            return False
        if answer is None:
            return True
        frame = self.channel.receive_frame()
        if frame is not None and frame[0] == "A":
            answer.value = frame[1]
            return True
        return False


def run_client(host: str) -> None:
    with socket.create_connection((host, PORT)) as connection:
        channel = Socket(connection)
        try:
            while True:
                frame = channel.receive_frame()
                if frame is None:
                    break
                kind, message = frame
                if kind == "F" and message == "":
                    return
                if kind not in ("Q", "M"):
                    raise RuntimeError("Unexpected server message.")
                sys.stdout.write(message)
                sys.stdout.flush()
                if kind == "Q":
                    reply = sys.stdin.readline()
                    if reply == "":
                        raise RuntimeError("Console input closed.")
                    if reply.endswith("\n"):
                        reply = reply[:-1]
                    if not channel.send_frame("A", reply):
                        break
        finally:
            channel.close()
    raise RuntimeError("Connection closed before the game ended.")


def run_server(humans: int, bots: int) -> None:
    players: List[Exchange] = []
    clients: List[Socket] = []
    listener: Optional[socket.socket] = None

    try:
        if humans > 0:
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("0.0.0.0", PORT))
            listener.listen(humans)
            print(f"Waiting for {humans} players on port {PORT}...", flush=True)
            for index in range(humans):
                connection, _ = listener.accept()
                channel = Socket(connection)
                if channel.send_frame("M", f"Connected as Player {index}.\n"):
                    print(f"Player {index} connected.", flush=True)
                clients.append(channel)
                players.append(ClientExchange(channel))

        rng = Mt19937.from_entropy()
        play(bots, players, sys.stdout, rng)

        for channel in clients:
            channel.send_frame("F", "")
    finally:
        if listener is not None:
            listener.close()
        for channel in clients:
            channel.close()
