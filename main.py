"""Command-line entry point for Boomerang Australia."""

import sys

from game import number, trim
from net import run_client, run_server


def main() -> int:
    arguments = sys.argv[1:]
    legacy = "--legacy" in arguments
    arguments = [argument for argument in arguments if argument != "--legacy"]
    try:
        if len(arguments) == 1 and trim(arguments[0]):
            run_client(trim(arguments[0]), None, not legacy)
            return 0
        if len(arguments) == 2:
            humans = number(arguments[0])
            bots = number(arguments[1])
            if (
                humans < 0
                or bots < 0
                or humans > 4
                or bots > 4
                or humans + bots < 2
                or humans + bots > 4
            ):
                raise ValueError("Use nonnegative counts totaling 2–4 players.")
            run_server(humans, bots)
            return 0

        print(
            "Usage: main.py <network players> <bots>\n"
            "       main.py [--legacy] <server host>",
            file=sys.stderr,
        )
        return 1
    except Exception as error:
        print(f"Boomerang Australia: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
