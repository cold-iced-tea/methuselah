"""A local browser client for Methuselah: a small server that owns the game, and a page that shows it.

Nothing here uses a model. The server is the only thing that touches the save, and everything it
sends has passed through the engine's own player-safe projection and then a list of named fields.
"""
