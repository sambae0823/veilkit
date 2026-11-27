"""Curated demo name lists (owner: demo).

Deliberately NOT the detector dictionary, so the benchmark is not circular.

* ``COMMON_FIRST_NAMES`` are ordinary first names picked by hand,
  independently of any library. Many of them naturally also appear in
  Faker's locale lists, which is what a real-world corpus looks like.
* ``RARE_FIRST_NAMES`` are deliberately unusual and are absent from every
  installed Faker locale first-name list (``tests/test_demo_names.py`` checks
  this), so a dictionary detector cannot find them. They show the benchmark's
  real failures.
* ``LAST_NAMES`` avoid ordinary English words, so corpus-learned surnames do
  not match unrelated prose.

Every name here is used only to build synthetic text; the combinations do not
describe real people.
"""

from __future__ import annotations

COMMON_FIRST_NAMES: tuple[str, ...] = (
    "Dana",
    "Maya",
    "Priya",
    "Marcus",
    "Elena",
    "Jonah",
    "Tessa",
    "Ravi",
    "Owen",
    "Nadia",
    "Lucas",
    "Sofia",
    "Daniel",
    "Hannah",
    "Aaron",
    "Leah",
    "Omar",
    "Clara",
    "Victor",
    "Julia",
    "Ethan",
    "Naomi",
    "Felix",
    "Irene",
    "Caleb",
    "Megan",
    "Derek",
    "Laura",
    "Kevin",
    "Rachel",
    "Simon",
    "Diana",
    "Brian",
    "Tara",
    "Gavin",
    "Monica",
    "Isaac",
    "Wendy",
    "Adrian",
    "Carmen",
)

RARE_FIRST_NAMES: tuple[str, ...] = (
    "Zephyrine",
    "Oriel",
    "Tavish",
    "Ysolde",
    "Ilsabet",
    "Anwen",
    "Elowen",
    "Wrenna",
    "Isembard",
    "Quillon",
)

LAST_NAMES: tuple[str, ...] = (
    "Lin",
    "Patel",
    "Novak",
    "Okafor",
    "Tanaka",
    "Fischer",
    "Kowalski",
    "Haddad",
    "Nguyen",
    "Castillo",
    "Esposito",
    "Ghosh",
    "Iqbal",
    "Jansen",
    "Lindqvist",
    "Mensah",
    "Nakamura",
    "Petrov",
    "Quintero",
    "Rasmussen",
    "Sato",
    "Varga",
    "Whitlock",
    "Zielinski",
    "Abernethy",
    "Thornquist",
    "Vashenko",
    "Quaresma",
    "Ellingboe",
    "Marchetti",
    "Oyelaran",
    "Szabo",
)
