"""Shelf prices, in scrip. PROVISIONAL: the yard is still changing them. Replace this table and run prove.py."""
SOURCE = "yard at 633e3ec"
PARTS = dict(
    pump=22_000,            # East Gate
    valve=5_200,            # Liaodong
    seals=650,              # Deshpande, a set
    wiring=6_500,           # Bhagirath, a harness
    board=19_000,           # Elbe
    exchanger=24_000,       # Elbe; two make a core (G: the shelf holds no part made to boil water)
    plate=3_500,            # Liaodong, a tonne
)
STUDY = PARTS | dict(wiring=14_000, plate=18_000)       # what docs/research/gearcity.md used, kept as a second check
