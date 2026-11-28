# Boomerang Australia in Python

A dependency-free Python 3 implementation of the same card game as the C++ and
Rust projects in `../code-CPP` and `../code-Rust`. It uses only the standard
library: sockets for networking, `unittest` for tests, and a small pure-Python
`std::mt19937` clone for reproducible games.

Start a server with the number of human players and bots. The total must be
between two and four. Start one client per human player in a separate terminal.

```sh
python3 main.py 1 1
python3 main.py 127.0.0.1
```

The server listens on TCP port 2048 when human players are present. The client
uses the same length-prefixed text protocol as the C++ and Rust versions and
can talk to either server. Select cards by their displayed letter or symbol and
activities by number; enter `0` to skip an activity. Invalid choices are retried
and disconnected players are replaced by bots. To run a complete game without
networking:

```sh
python3 main.py 0 4
```

## Project layout

- `deck.py` — the 28 Australia cards and scoring metadata.
- `game.py` — drafting, scoring, regional bonuses, bot choices, and ranking.
- `rng.py` — `std::mt19937`-compatible generator and shuffle.
- `net.py` — TCP server/client with `M` / `Q` / `A` / `F` frames.
- `main.py` — command-line parsing and error handling.

## Testing

```sh
python3 -m unittest discover -s tests -v
```

The 9 tests cover input parsing, card data, generator/shuffle parity with
libstdc++, a seeded four-bot game whose log is byte-identical to the C++
version, disconnect fallback, and invalid player counts.

See `architecture.mmd`, `flowchart.mmd`, and `dynamics.mmd` for diagrams.
Rendered PNG versions are in `diagrams/`.
