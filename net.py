"""TCP server/client speaking the v1 UI protocol with legacy text fallback."""

import socket
import sys
from typing import List, Optional, Union

from game import Answer, Exchange, play, render_prompt
from protocol import (
    HELLO_TIMEOUT,
    PORT,
    Answer as WireAnswer,
    Choice as WireChoice,
    Finish,
    Frame,
    Hello,
    Message,
    Prompt as WirePrompt,
    encode_frame,
    read_frame,
    read_optional_hello,
    valid_answer,
)
from rng import Mt19937
from ui import ClientUi, TerminalUi


class Socket:
    """A buffered channel carrying ``type + length + '\\n' + payload`` frames."""

    def __init__(self, connection: socket.socket):
        self.connection = connection
        self.reader = connection.makefile("rb")

    def send_frame(self, kind: str, payload: str) -> bool:
        try:
            data = encode_frame(kind, payload)
        except ValueError:
            return False
        try:
            self.connection.sendall(data)
            return True
        except OSError:
            return False

    def receive_frame(self) -> Optional[Frame]:
        return read_frame(self.reader)

    def close(self) -> None:
        try:
            self.reader.close()
        except OSError:
            pass
        try:
            self.connection.close()
        except OSError:
            pass


def _message_text(payload: str) -> str:
    """Accept both structured ``M`` payloads and legacy plain text."""
    if payload.lstrip().startswith("{"):
        try:
            return Message.from_json(payload).text
        except (TypeError, ValueError):
            pass
    return payload


def _finish_text(payload: str) -> Optional[str]:
    """Accept both structured ``F`` payloads and the legacy empty payload."""
    if payload == "":
        return ""
    if payload.lstrip().startswith("{"):
        try:
            return Finish.from_json(payload).text
        except (TypeError, ValueError):
            pass
    return None


class ClientExchange:
    """Bridges the game engine to one connected client."""

    def __init__(
        self, connection: socket.socket, hello_timeout: float = HELLO_TIMEOUT
    ):
        self.structured = read_optional_hello(connection, hello_timeout) is not None
        self.channel = Socket(connection)
        self.prompt_number = 0

    def send(
        self, message: Union[str, WirePrompt], answer: Optional[Answer]
    ) -> bool:
        if answer is None:
            return self._notify(str(message))
        return self._ask(message, answer)

    def finish(self) -> bool:
        payload = Finish().to_json() if self.structured else ""
        return self.channel.send_frame("F", payload)

    def _notify(self, message: str) -> bool:
        payload = Message(text=message).to_json() if self.structured else message
        return self.channel.send_frame("M", payload)

    def _ask(self, prompt: WirePrompt, answer: Answer) -> bool:
        if self.structured:
            return self._ask_structured(prompt, answer)
        if not self.channel.send_frame("Q", render_prompt(prompt)):
            return False
        frame = self.channel.receive_frame()
        if frame is not None and frame[0] == "A":
            answer.value = frame[1]
            return True
        return False

    def _ask_structured(self, prompt: WirePrompt, answer: Answer) -> bool:
        while True:
            if prompt.notice:
                self._notify(prompt.notice.strip() + "\n")
            self.prompt_number += 1
            prompt_id = f"p{self.prompt_number}"
            question = WirePrompt(
                id=prompt_id,
                title=prompt.title,
                mode=prompt.mode,
                choices=[
                    WireChoice(c.id, c.label, dict(c.attributes))
                    for c in prompt.choices
                ],
                allow_text=prompt.allow_text,
            )
            if not self.channel.send_frame("P", question.to_json()):
                return False
            frame = self.channel.receive_frame()
            if frame is None:
                return False
            if frame[0] != "A":
                self._notify("Expected an answer frame.\n")
                continue
            try:
                reply = WireAnswer.from_json(frame[1])
            except (TypeError, ValueError):
                self._notify("Invalid answer.\n")
                continue
            if reply.id != prompt_id:
                self._notify("Answer does not match the current prompt.\n")
                continue
            if not valid_answer(question, reply.value):
                self._notify("That answer is not one of the choices.\n")
                continue
            answer.value = reply.value
            return True


def run_client(
    host: str, ui: Optional[ClientUi] = None, structured: bool = True
) -> None:
    if ui is None:
        ui = TerminalUi()
    with socket.create_connection((host, PORT)) as connection:
        channel = Socket(connection)
        try:
            if structured and not channel.send_frame(
                "H", Hello(ui="terminal").to_json()
            ):
                raise RuntimeError("Unable to send the hello frame.")
            while True:
                frame = channel.receive_frame()
                if frame is None:
                    break
                kind, payload = frame
                if kind == "F":
                    if _finish_text(payload) is not None:
                        ui.finished()
                        return
                    raise RuntimeError("Unexpected server message.")
                if kind == "M":
                    ui.show(_message_text(payload))
                    continue
                if kind == "Q":
                    reply = ui.ask(payload)
                    payload = reply
                elif kind == "P":
                    prompt = WirePrompt.from_json(payload)
                    reply = ui.ask(prompt)
                    payload = WireAnswer(id=prompt.id, value=reply).to_json()
                else:
                    raise RuntimeError("Unexpected server message.")
                if not channel.send_frame("A", payload):
                    break
        finally:
            channel.close()
    raise RuntimeError("Connection closed before the game ended.")


def run_server(humans: int, bots: int) -> None:
    exchanges: List[ClientExchange] = []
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
                exchange = ClientExchange(connection)
                if exchange.send(f"Connected as Player {index}.\n", None):
                    print(f"Player {index} connected.", flush=True)
                exchanges.append(exchange)

        rng = Mt19937.from_entropy()
        play(bots, list(exchanges), sys.stdout, rng)

        for exchange in exchanges:
            exchange.finish()
    finally:
        if listener is not None:
            listener.close()
        for exchange in exchanges:
            exchange.channel.close()
