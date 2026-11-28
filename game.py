"""Game engine: drafting, scoring, regional bonuses and final ranking."""

import io
from dataclasses import dataclass, field, replace
from typing import List, Optional, Protocol, Sequence, Set, TextIO, Tuple, Union

from deck import (
    ACTIVITIES,
    ANIMALS,
    COLLECTIONS,
    COLLECTION_POINTS,
    DECK,
    PAIR_POINTS,
    REGIONS,
)
from protocol import Choice, Prompt
from rng import Mt19937, shuffle, uniform

CATEGORIES = (
    "Throw and catch",
    "Tourist sites",
    "Collections",
    "Animals",
    "Activities",
    "Region bonus",
)
ACTIVITY_POINTS = (0, 0, 2, 4, 7, 10, 15)
REGION_CARDS = [
    [card_id for card_id, card in enumerate(DECK) if card.region == region]
    for region in range(len(REGIONS))
]
DIGITS = "0123456789"


@dataclass
class Answer:
    """Mutable holder so an exchange can write the player's reply."""

    value: str = ""


class Exchange(Protocol):
    """A null answer requests an update; False hands control to a bot.

    Updates are plain text; questions are structured prompts.
    """

    def send(self, message: Union[str, Prompt], answer: Optional[Answer]) -> bool:
        ...


@dataclass
class Player:
    exchange: Optional[Exchange] = None
    replaced: bool = False
    hand: List[int] = field(default_factory=list)
    draft: List[int] = field(default_factory=list)
    visited: Set[int] = field(default_factory=set)
    completed: Set[int] = field(default_factory=set)
    used: Set[int] = field(default_factory=set)
    totals: List[int] = field(default_factory=lambda: [0] * 6)


def trim(input_text: str) -> str:
    return input_text.strip(" \t\r\n")


def number(input_text: str) -> int:
    value = trim(input_text)
    if value.startswith("+"):
        value = value[1:]
    if not value or value[0] not in DIGITS:
        return -1
    if not all(character in DIGITS for character in value):
        return -1
    result = int(value)
    return result if result <= 2_147_483_647 else -1


def total(points: Sequence[int]) -> int:
    return sum(points)


def player_name(identifier: int) -> str:
    return f"Player {identifier}"


def show_cards(out: io.StringIO, cards: Sequence[int], start: int = 0) -> None:
    for card_id in cards[start:]:
        card = DECK[card_id]
        out.write(
            f"  [{card.site}] {card.name} ({card.number}), "
            f"{REGIONS[card.region]} | {COLLECTIONS[card.collection]} | "
            f"{ANIMALS[card.animal]} | {ACTIVITIES[card.activity]}\n"
        )


def card_choice(card_id: int) -> Choice:
    card = DECK[card_id]
    return Choice(
        id=card.site,
        label=card.name,
        attributes={
            "Number": str(card.number),
            "Region": REGIONS[card.region],
            "Collection": COLLECTIONS[card.collection],
            "Animal": ANIMALS[card.animal],
            "Activity": ACTIVITIES[card.activity],
        },
    )


def draft_prompt(player: Player, is_throw: bool) -> Prompt:
    return Prompt(
        title=(
            "Choose your hidden Throw card."
            if is_throw
            else "Choose a card to draft."
        ),
        mode="cards",
        choices=[card_choice(card_id) for card_id in player.hand],
    )


def activity_prompt(options: Sequence[Tuple[int, int]]) -> Prompt:
    choices = [Choice("0", "Skip")]
    for index, (activity, points) in enumerate(options):
        choices.append(
            Choice(
                str(index + 1),
                ACTIVITIES[activity],
                {"Points": str(points)},
            )
        )
    return Prompt(
        title=(
            "Choose one activity to score. "
            "Each activity can be scored once per game."
        ),
        mode="buttons",
        choices=choices,
    )


def render_prompt(prompt: Prompt) -> str:
    """Render a structured prompt as the original legacy question text."""
    output = io.StringIO()
    output.write(prompt.notice)
    output.write(f"\n{prompt.title}\n")
    if prompt.mode == "cards":
        for choice in prompt.choices:
            attributes = choice.attributes
            output.write(
                f"  [{choice.id}] {choice.label} ({attributes['Number']}), "
                f"{attributes['Region']} | {attributes['Collection']} | "
                f"{attributes['Animal']} | {attributes['Activity']}\n"
            )
        output.write("Type a card letter or symbol: ")
    elif prompt.mode == "buttons":
        for choice in prompt.choices:
            points = choice.attributes.get("Points")
            suffix = f", {points} points" if points is not None else ""
            output.write(f"  {choice.id}) {choice.label}{suffix}\n")
        output.write("Type a number: ")
    else:
        output.write("Type an answer: ")
    return output.getvalue()


def contact(
    player: Player, message: Union[str, Prompt], answer: Optional[Answer]
) -> bool:
    if player.exchange is None:
        return False
    connected = player.exchange.send(message, answer)
    if not connected:
        player.exchange = None
        player.replaced = True
    return connected


def publish(players: List[Player], log: TextIO, message: str) -> None:
    for index, player in enumerate(players):
        if player.replaced:
            player.replaced = False
            notice = f"{player_name(index)} disconnected. A bot takes over.\n"
            log.write(notice)
            for other in players:
                contact(other, notice, None)

    for player in players:
        contact(player, message, None)


def draft_card(player: Player, is_throw: bool, random: Mt19937) -> None:
    question = draft_prompt(player, is_throw)
    answer = Answer()
    chosen = None
    while contact(player, question, answer):
        reply = trim(answer.value)
        if len(reply) == 1:
            site = reply.upper()
            for position, option in enumerate(question.choices):
                if option.id == site:
                    chosen = position
                    break
        if chosen is not None:
            break
        question = replace(question, notice="That card is not in your hand. ")

    if chosen is None:
        chosen = uniform(random, len(player.hand))
    player.draft.append(player.hand.pop(chosen))


def score_activity(player: Player, options: List[Tuple[int, int]]) -> int:
    if not options:
        return 0

    best = 0
    for index in range(1, len(options)):
        if options[index][1] > options[best][1]:
            best = index
    choice = best + 1 if options[best][1] > 0 else 0

    question = activity_prompt(options)
    answer = Answer()
    while contact(player, question, answer):
        parsed = number(answer.value)
        if 0 <= parsed <= len(options):
            choice = parsed
            break
        question = replace(question, notice="That number is not one of the choices. ")

    if choice == 0:
        return 0
    activity, points = options[choice - 1]
    player.used.add(activity)
    return points


def score(player: Player) -> List[int]:
    points = [0] * 6
    points[0] = abs(DECK[player.draft[0]].number - DECK[player.draft[-1]].number)

    animal_counts = [0] * len(ANIMALS)
    activity_counts = [0] * len(ACTIVITIES)
    activity_order: List[int] = []
    for card_id in player.draft:
        card = DECK[card_id]
        if card_id not in player.visited:
            points[1] += 1
        player.visited.add(card_id)
        points[2] += COLLECTION_POINTS[card.collection]
        animal_counts[card.animal] += 1
        if activity_counts[card.activity] == 0 and card.activity != 0:
            activity_order.append(card.activity)
        activity_counts[card.activity] += 1

    if points[2] <= 7:
        points[2] *= 2
    for animal in range(1, len(animal_counts)):
        points[3] += (animal_counts[animal] // 2) * PAIR_POINTS[animal]

    options: List[Tuple[int, int]] = []
    for activity in activity_order:
        if activity not in player.used:
            options.append(
                (activity, ACTIVITY_POINTS[min(activity_counts[activity], 6)])
            )
    points[4] = score_activity(player, options)
    return points


def score_round(
    players: List[Player], claimed: Set[int], round_number: int, log: TextIO
) -> None:
    claimed_this_round = set(claimed)
    results = io.StringIO()
    results.write(f"\nScores for round {round_number}:\n")

    for index, player in enumerate(players):
        points = score(player)
        completed: List[str] = []
        for region, region_name in enumerate(REGIONS):
            if region in player.completed:
                continue
            if all(card_id in player.visited for card_id in REGION_CARDS[region]):
                player.completed.add(region)
                completed.append(region_name)
                claimed_this_round.add(region)
                if region not in claimed:
                    points[5] += 3

        results.write(f"{player_name(index)} drafted:\n")
        show_cards(results, player.draft)
        for category, value in zip(CATEGORIES, points):
            results.write(f"  {category}: {value}\n")
        results.write(f"  Round total: {total(points)}\n")
        for region_name in completed:
            results.write(f"  Completed region: {region_name}\n")
        player.totals = [
            existing + gained for existing, gained in zip(player.totals, points)
        ]

    claimed.clear()
    claimed.update(claimed_this_round)
    text = results.getvalue()
    log.write(text)
    publish(players, log, text)


def finish(players: List[Player], log: TextIO) -> None:
    def ranking_key(identifier: int) -> Tuple[int, int]:
        return total(players[identifier].totals), players[identifier].totals[0]

    order = sorted(range(len(players)), key=ranking_key, reverse=True)
    output = io.StringIO()
    output.write("\n================ Final scores ================\n")
    winners = ""
    rank = 1
    for position, identifier in enumerate(order):
        if position > 0 and ranking_key(identifier) != ranking_key(
            order[position - 1]
        ):
            rank = position + 1
        if rank == 1:
            if winners:
                winners += " and "
            winners += player_name(identifier)
        output.write(
            f"{rank}. {player_name(identifier)}: {total(players[identifier].totals)} points\n"
        )
        for category, value in zip(CATEGORIES, players[identifier].totals):
            output.write(f"     {category}: {value}\n")
    output.write(f"\nThe winner is {winners}!\n")

    text = output.getvalue()
    log.write(text)
    publish(players, log, text)


def play(
    bots: int,
    humans: Sequence[Exchange],
    log: TextIO,
    random: Mt19937,
) -> None:
    player_count = len(humans) + bots
    if (
        bots < 0
        or bots > 4
        or len(humans) > 4
        or player_count < 2
        or player_count > 4
    ):
        raise ValueError("The game requires 2–4 players.")

    players = [Player(exchange=exchange) for exchange in humans]
    players.extend(Player() for _ in range(bots))

    start = (
        f"Boomerang Australia starts: {len(players)} players, 4 rounds.\n"
    )
    log.write(start)
    publish(players, log, start)

    claimed: Set[int] = set()
    for round_number in range(1, 5):
        message = f"\nRound {round_number} started.\n"
        log.write(message)
        publish(players, log, message)

        shuffled = list(range(len(DECK)))
        shuffle(shuffled, random)
        for index, player in enumerate(players):
            player.hand = shuffled[index * 7 : (index + 1) * 7]
            player.draft.clear()

        for player in players:
            draft_card(player, True, random)

        for step in range(1, 6):
            # Rotating hands forward passes every hand simultaneously.
            for index in range(len(players) - 1, 0, -1):
                players[index].hand, players[index - 1].hand = (
                    players[index - 1].hand,
                    players[index].hand,
                )

            drafts = io.StringIO()
            drafts.write(
                f"\nDrafted cards after step {step} (Throw cards are hidden):\n"
            )
            for index, player in enumerate(players):
                draft_card(player, False, random)
                drafts.write(f"{player_name(index)}:\n")
                show_cards(drafts, player.draft, 1)
            publish(players, log, drafts.getvalue())

        throws = io.StringIO()
        throws.write("\nThe Throw cards are revealed:\n")
        for index in range(len(players)):
            passed = players[(index + 1) % len(players)].hand[0]
            players[index].draft.append(passed)
            throws.write(f"{player_name(index)}:\n")
            show_cards(throws, players[index].draft[:1])
        publish(players, log, throws.getvalue())

        score_round(players, claimed, round_number, log)

    finish(players, log)
