"""The 28 Australia cards and their scoring metadata."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    site: str
    name: str
    region: int
    number: int
    collection: int
    animal: int
    activity: int


REGIONS = (
    "Western Australia",
    "Northern Territory",
    "Queensland",
    "South Australia",
    "New South Wales",
    "Victoria",
    "Tasmania",
)

COLLECTIONS = ("-", "Leaves", "Wildflowers", "Shells", "Souvenirs")
COLLECTION_POINTS = (0, 1, 2, 3, 5)
ANIMALS = ("-", "Kangaroos", "Emus", "Wombats", "Koalas", "Platypuses")
PAIR_POINTS = (0, 3, 4, 5, 7, 9)
ACTIVITIES = ("-", "Bushwalking", "Indigenous Culture", "Sightseeing", "Swimming")

DECK = (
    Card("A", "The Bungle Bungles", 0, 1, 1, 0, 2),
    Card("B", "The Pinnacles", 0, 1, 0, 1, 3),
    Card("C", "Margaret River", 0, 1, 3, 1, 0),
    Card("D", "Kalbarri National Park", 0, 1, 2, 0, 1),
    Card("E", "Uluru", 1, 4, 0, 2, 2),
    Card("F", "Kakadu National Park", 1, 4, 0, 3, 3),
    Card("G", "Nitmiluk National Park", 1, 4, 3, 5, 0),
    Card("H", "King's Canyon", 1, 4, 0, 4, 4),
    Card("I", "The Great Barrier Reef", 2, 6, 2, 0, 3),
    Card("J", "The Whitsundays", 2, 6, 0, 1, 2),
    Card("K", "Daintree Rainforest", 2, 6, 4, 0, 1),
    Card("L", "Surfers Paradise", 2, 6, 2, 0, 4),
    Card("M", "Barossa Valley", 3, 3, 0, 4, 1),
    Card("N", "Lake Eyre", 3, 3, 0, 2, 4),
    Card("O", "Kangaroo Island", 3, 3, 0, 1, 1),
    Card("P", "Mount Gambier", 3, 3, 2, 0, 3),
    Card("Q", "Blue Mountains", 4, 5, 0, 3, 2),
    Card("R", "Sydney Harbour", 4, 5, 0, 2, 3),
    Card("S", "Bondi Beach", 4, 5, 0, 3, 4),
    Card("T", "Hunter Valley", 4, 5, 0, 2, 1),
    Card("U", "Melbourne", 5, 2, 0, 3, 1),
    Card("V", "The MCG", 5, 2, 1, 0, 2),
    Card("W", "Twelve Apostles", 5, 2, 3, 0, 4),
    Card("X", "Royal Exhibition Building", 5, 2, 1, 5, 0),
    Card("Y", "Salamanca Markets", 6, 7, 1, 2, 0),
    Card("Z", "Mount Wellington", 6, 7, 0, 4, 3),
    Card("*", "Port Arthur", 6, 7, 1, 0, 2),
    Card("-", "Richmond", 6, 7, 0, 1, 4),
)
