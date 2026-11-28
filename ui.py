"""Presentation seam for the network client, with a terminal implementation."""

import sys
from typing import Protocol, Union

from game import render_prompt
from protocol import Prompt


class ClientUi(Protocol):
    """The client loop only depends on these three operations."""

    def show(self, message: str) -> None:
        ...

    def ask(self, prompt: Union[str, Prompt]) -> str:
        ...

    def finished(self) -> None:
        ...


class TerminalUi:
    def show(self, message: str) -> None:
        sys.stdout.write(message)
        sys.stdout.flush()

    def ask(self, prompt: Union[str, Prompt]) -> str:
        text = prompt if isinstance(prompt, str) else render_prompt(prompt)
        sys.stdout.write(text)
        sys.stdout.flush()
        reply = sys.stdin.readline()
        if reply == "":
            raise RuntimeError("Console input closed.")
        return reply[:-1] if reply.endswith("\n") else reply

    def finished(self) -> None:
        pass
