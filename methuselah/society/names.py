"""World-bible-grounded Ceres resident naming and culture pools.

From docs/world-bible.md: Belter ancestry leans African and South Asian,
by emigration wave, with mixed spacer lineages (European, Middle Eastern,
East Asian, Latin American). Age distribution skews young (mostly under 40).
"""

from __future__ import annotations

import random

# Weighted toward African and South Asian heritage, plus mixed Belt lineages.
FIRST_NAMES_PRIMARY = (
    "Amina", "Chidi", "Ngozi", "Kwame", "Zainab", "Tendai", "Folake", "Babatunde",
    "Ife", "Tariro", "Seko", "Wambui", "Kagiso", "Naledi", "Olu", "Sadiq",
    "Abebe", "Desta", "Femi", "Halima", "Jabari", "Kemi", "Lekan", "Mansa",
    "Nuru", "Obinna", "Rufaro", "Sefu", "Thabo", "Yemi", "Zuri", "Ayo",
    "Ananya", "Rohan", "Priya", "Vikram", "Kavya", "Arjun", "Deepa", "Siddharth",
    "Neha", "Karthik", "Ishita", "Dev", "Aditi", "Pranav", "Shruti", "Nikhil",
    "Aarav", "Meenakshi", "Sanjay", "Tanvi", "Harsh", "Lakshmi", "Farhan", "Ayesha",
    "Imran", "Sana", "Tariq", "Nadia", "Bilal", "Rania", "Yusuf", "Mariam",
)

FIRST_NAMES_SECONDARY = (
    "Ines", "Mateo", "Camila", "Diego", "Rosa", "Tomas", "Astrid", "Henrik",
    "Maja", "Lukas", "Klara", "Soren", "Linnea", "Mikkel", "Hanna", "Oskar",
    "Mei", "Wei", "Jian", "Hua", "Kenji", "Sora", "Yuki", "Haruto",
    "Nadia", "Elena", "Marek", "Petra", "Davor", "Leila", "Samir", "Karim",
)

SURNAMES_PRIMARY = (
    "Okafor", "Adeyemi", "Mensah", "Diallo", "Ndiaye", "Mwangi", "Kamau", "Osei",
    "Boateng", "Traore", "Seko", "Ndlovu", "Dlamini", "Banda", "Phiri", "Moyo",
    "Tadesse", "Bekele", "Desta", "Kassa", "Abara", "Eze", "Nwankwo", "Chukwu",
    "Adegoke", "Balo", "Soro", "Kouyate", "Toumani", "Mbeki", "Chikondi", "Bwalya",
    "Rao", "Bhatt", "Patel", "Nair", "Iyer", "Deshmukh", "Kulkarni", "Reddy",
    "Menon", "Pillai", "Sharma", "Verma", "Kapoor", "Malhotra", "Das", "Bose",
    "Chatterjee", "Sen", "Rajan", "Subramanian", "Krishnan", "Khan", "Qureshi", "Malik",
    "Siddiqui", "Hussain", "Rahman", "Ahmed", "Begum", "Farooq", "Mirza", "Raza",
)

SURNAMES_SECONDARY = (
    "Lindqvist", "Sorensen", "Keller", "Solis", "Castellanos", "Vermeer", "Maki", "Haddad",
    "Barrow", "Taleb", "Novak", "Kowalski", "Silva", "Mendes", "Ortega", "Vargas",
    "Chen", "Lin", "Wu", "Zhou", "Tanaka", "Sato", "Watanabe", "Khoury",
    "Abbas", "Mansour", "Jensen", "Holm", "Berg", "Richter", "Vogel", "Costa",
)

AMBITIONS = (
    ("save-for-berth", 24),
    ("learn-trade", 22),
    ("steady-living", 22),
    ("move-up-ring", 16),
    ("buy-bot", 8),
    ("pay-off-debt", 8),
)


def generate_name(rng: random.Random) -> str:
    first_pool = FIRST_NAMES_PRIMARY if rng.random() < 0.72 else FIRST_NAMES_SECONDARY
    last_pool = SURNAMES_PRIMARY if rng.random() < 0.72 else SURNAMES_SECONDARY
    return f"{rng.choice(first_pool)} {rng.choice(last_pool)}"


def generate_age(rng: random.Random) -> int:
    # World bible: "mostly under 40"
    r = rng.random()
    if r < 0.42:
        return rng.randint(18, 28)
    if r < 0.78:
        return rng.randint(29, 40)
    if r < 0.93:
        return rng.randint(41, 55)
    return rng.randint(56, 72)


def generate_ambition(rng: random.Random) -> str:
    roll = rng.randrange(100)
    acc = 0
    for kind, weight in AMBITIONS:
        acc += weight
        if roll < acc:
            return kind
    return "steady-living"
