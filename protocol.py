"""The v1 structured UI protocol shared by the Python client and server.

Frames are ``<type><utf8-byte-length>\\n<payload>``.  Structured payloads are
compact JSON objects; a client may announce support for them with an ``H``
frame.  A connection without a valid hello keeps speaking the original text
protocol.
"""

import json
import select
import socket
from dataclasses import dataclass, field
from typing import BinaryIO, Dict, List, Optional, Tuple

PORT = 2048
MAX_FRAME = 65536
HELLO_TIMEOUT = 0.1
MODES = ("cards", "buttons", "text")

Frame = Tuple[str, str]
Header = Tuple[str, int]


# ---------------------------------------------------------------------------
# Framing


def encode_frame(kind: str, payload: str) -> bytes:
    """Encode one frame; the length counts UTF-8 bytes, not characters."""
    if len(kind) != 1 or not kind.isascii():
        raise ValueError("A frame type is one ASCII character.")
    data = payload.encode("utf-8")
    if len(data) > MAX_FRAME:
        raise ValueError(f"A frame payload exceeds {MAX_FRAME} bytes.")
    return f"{kind}{len(data)}\n".encode("ascii") + data


def parse_header(line: bytes) -> Optional[Header]:
    """Return ``(kind, payload length)`` for a complete header line."""
    if not line.endswith(b"\n"):
        return None
    header = line[:-1]
    if len(header) < 2 or len(header) > 7 or not header[1:].isdigit():
        return None
    size = int(header[1:])
    if size > MAX_FRAME:
        return None
    return header[:1].decode("ascii", errors="replace"), size


def decode_frame(data: bytes) -> Optional[Frame]:
    """Decode a complete frame, or ``None`` if the bytes are malformed."""
    line, separator, payload = data.partition(b"\n")
    if not separator:
        return None
    parsed = parse_header(line + separator)
    if parsed is None:
        return None
    kind, size = parsed
    if len(payload) != size:
        return None
    return kind, payload.decode("utf-8", errors="replace")


def _read_exact(reader: BinaryIO, size: int) -> Optional[bytes]:
    chunks: List[bytes] = []
    remaining = size
    while remaining:
        try:
            chunk = reader.read(remaining)
        except OSError:
            return None
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(reader: BinaryIO) -> Optional[Frame]:
    """Read one frame from a buffered binary reader."""
    try:
        line = reader.readline()
    except OSError:
        return None
    parsed = parse_header(line)
    if parsed is None:
        return None
    payload = _read_exact(reader, parsed[1])
    if payload is None:
        return None
    return decode_frame(line + payload)


def _recv_exact(connection: socket.socket, size: int) -> Optional[bytes]:
    chunks: List[bytes] = []
    remaining = size
    while remaining:
        chunk = connection.recv(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_optional_hello(
    connection: socket.socket, timeout: float = HELLO_TIMEOUT
) -> Optional["Hello"]:
    """Read the first frame if it is a valid v1 structured hello.

    A short timeout keeps legacy clients (which send nothing) working.  Socket
    timeouts are restored before returning, so later frame reads stay blocking.
    """
    try:
        ready, _, _ = select.select([connection], [], [], timeout)
        if not ready:
            return None
        previous_timeout = connection.gettimeout()
        connection.settimeout(timeout)
        try:
            line = bytearray()
            while len(line) < 8:
                byte = connection.recv(1)
                if not byte:
                    return None
                line += byte
                if byte == b"\n":
                    break
            else:
                return None
            parsed = parse_header(bytes(line))
            if parsed is None:
                return None
            payload = _recv_exact(connection, parsed[1])
        except OSError:
            return None
        finally:
            connection.settimeout(previous_timeout)
    except (OSError, ValueError):
        return None
    if payload is None:
        return None
    frame = decode_frame(bytes(line) + payload)
    if frame is None or frame[0] != "H":
        return None
    try:
        return Hello.from_json(frame[1])
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Structured payloads


def _require_keys(data: object, keys: set) -> Dict[str, object]:
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError("Unexpected JSON object.")
    return data


@dataclass
class Hello:
    v: int = 1
    structured: bool = True
    ui: str = "terminal"

    def to_dict(self) -> Dict[str, object]:
        return {"v": self.v, "structured": self.structured, "ui": self.ui}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: object) -> "Hello":
        value = _require_keys(data, {"v", "structured", "ui"})
        if (
            value["v"] != 1
            or value["structured"] is not True
            or not isinstance(value["ui"], str)
        ):
            raise ValueError("Unsupported hello.")
        return cls(ui=value["ui"])

    @classmethod
    def from_json(cls, payload: str) -> "Hello":
        return cls.from_dict(json.loads(payload))


@dataclass
class Choice:
    id: str
    label: str
    attributes: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "attributes": dict(self.attributes),
        }

    @classmethod
    def from_dict(cls, data: object) -> "Choice":
        value = _require_keys(data, {"id", "label", "attributes"})
        if (
            not isinstance(value["id"], str)
            or not value["id"]
            or not isinstance(value["label"], str)
            or not isinstance(value["attributes"], dict)
            or not all(
                isinstance(key, str) and isinstance(item, str)
                for key, item in value["attributes"].items()
            )
        ):
            raise ValueError("Invalid choice.")
        return cls(value["id"], value["label"], dict(value["attributes"]))


@dataclass
class Prompt:
    """Engine prompt; the transport assigns ``id`` before sending it."""

    title: str
    mode: str
    choices: List[Choice] = field(default_factory=list)
    allow_text: bool = True
    # Engine-only retry hint, never serialised onto the wire.
    notice: str = ""
    id: str = ""

    def to_dict(self) -> Dict[str, object]:
        if self.mode not in MODES or not self.id:
            raise ValueError("A wire prompt needs a valid mode and id.")
        return {
            "kind": "prompt",
            "id": self.id,
            "title": self.title,
            "mode": self.mode,
            "choices": [choice.to_dict() for choice in self.choices],
            "allowText": self.allow_text,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: object) -> "Prompt":
        value = _require_keys(
            data,
            {"kind", "id", "title", "mode", "choices", "allowText"},
        )
        if (
            value["kind"] != "prompt"
            or not isinstance(value["id"], str)
            or not value["id"]
            or not isinstance(value["title"], str)
            or value["mode"] not in MODES
            or not isinstance(value["choices"], list)
            or not isinstance(value["allowText"], bool)
        ):
            raise ValueError("Invalid prompt.")
        return cls(
            id=value["id"],
            title=value["title"],
            mode=value["mode"],
            choices=[Choice.from_dict(choice) for choice in value["choices"]],
            allow_text=value["allowText"],
        )

    @classmethod
    def from_json(cls, payload: str) -> "Prompt":
        return cls.from_dict(json.loads(payload))


@dataclass
class Answer:
    id: str
    value: str

    def to_dict(self) -> Dict[str, object]:
        return {"id": self.id, "value": self.value}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: object) -> "Answer":
        value = _require_keys(data, {"id", "value"})
        if not isinstance(value["id"], str) or not isinstance(value["value"], str):
            raise ValueError("Invalid answer.")
        return cls(value["id"], value["value"])

    @classmethod
    def from_json(cls, payload: str) -> "Answer":
        return cls.from_dict(json.loads(payload))


@dataclass
class Message:
    text: str

    def to_dict(self) -> Dict[str, object]:
        return {"kind": "message", "text": self.text}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: object) -> "Message":
        value = _require_keys(data, {"kind", "text"})
        if value["kind"] != "message" or not isinstance(value["text"], str):
            raise ValueError("Invalid message.")
        return cls(value["text"])

    @classmethod
    def from_json(cls, payload: str) -> "Message":
        return cls.from_dict(json.loads(payload))


@dataclass
class Finish:
    text: str = "Game finished."

    def to_dict(self) -> Dict[str, object]:
        return {"kind": "finish", "text": self.text}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: object) -> "Finish":
        value = _require_keys(data, {"kind", "text"})
        if value["kind"] != "finish" or not isinstance(value["text"], str):
            raise ValueError("Invalid finish.")
        return cls(value["text"])

    @classmethod
    def from_json(cls, payload: str) -> "Finish":
        return cls.from_dict(json.loads(payload))


def valid_answer(prompt: Prompt, value: str) -> bool:
    """Accept a choice id, or any non-empty text for free-form prompts."""
    if not isinstance(value, str):
        return False
    if prompt.mode == "text":
        return bool(value)
    return any(choice.id == value for choice in prompt.choices)
