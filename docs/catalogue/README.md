# The catalogue: everything there is, made in bulk

Kash wants a huge amount of data: every kind of item, shop, job, custom and person, starting from the real world of 2026 and growing up to 14 August 2180. It is made in two passes.

1. **Wide.** Many agents each take one area and list 40 things. Words, not sums. Kash and Ozymandias pick what has the right feel.
2. **Deep.** What was picked goes through generators, the way ship parts did: what it is made of, who makes it, hours of work, price, wear, and what it grew out of. Generators then make the rest within the taste the picks set.

Everything here is **(proposed)** until Kash picks it. Nothing in `catalogue/` is a fact of the world yet, and no game code may read it.

## Before writing

Read, in this order: `docs/history.md`, `docs/danger-and-characters.md` (its hard limits are absolute), `docs/places/ledger.md`, `docs/places/pay-and-prices.md`, `docs/places/names.md`. Then whatever your area needs: `docs/places/*.md`, `docs/companies.md` and `docs/companies/`, `docs/parts.md`, `docs/economy.md`. `docs/world-bible.md` is older: where it disagrees, history.md wins.

## The feel

- **It works.** Hard science. If it breaks physics, chemistry or the pay table, drop it.
- **Quiet technology.** Good machines are plain, repairable and out of the way, like the technology in Villeneuve's Dune. Nobody admires a thing that works.
- **Everything came from something.** A thing of 2180 has a parent, a grandparent and a real ancestor from 2026 or before.
- **Believable but insane.** The strange things are strange because people adapted sensibly to a strange place. From inside, it makes sense.
- **Nothing is wasted.** Old things get second lives. Old skills and old friends matter again.
- **America makes the new and breaks it. Europe keeps the old going and cannot make the new. Ceres is a merchant republic** of old water families, port money and workers. Do not make any people one thing, and never make a people a joke.
- **Most of it is ordinary.** Out of 40: about 25 that people use without thinking, 12 with something odd, 3 that a player would tell a friend about.

## What spoils it

- Names that say what the thing does. Companies are named after places, rivers, families or something dull. Tools and shops are named the way people really name them: badly, shortly, after somebody, or not at all.
- quantum, neural, nano, cyber, plasma, holo, smart, omni, synth, neo, void, nova, nexus, aether.
- The names language models love: Elara, Kael, Voss, Vance, Thorne, Lyra, Zara, Jax, Kaelen, Chen Wei, Sarah Chen, Marcus. No famous person's name.
- A mysterious past, a dark secret, "but nobody knows why". Say why.
- The same trick twice. If two entries could swap names, cut one.
- Real companies and real brands as going concerns in 2180.
- Prices from the air. Compare with a shift: 130 scrip unskilled, 275 skilled. Noodles are 6.

## The format

One JSON object a line in `catalogue/wide/<area>.jsonl`, 40 lines, UTF-8. Every key is present; use `null` when it does not apply.

| Key | What |
|---|---|
| `id` | `<area>/<short-name>`, lower case with hyphens |
| `name` | What people call it |
| `kind` | One or two plain words |
| `what` | One or two sentences. What you would see or hold |
| `since` | The year it appeared, a whole number |
| `grew_out_of` | Its parent, then the real ancestor from 2026 or before |
| `who_makes` | Maker, owner or place |
| `who_uses` | Who, and for what |
| `made_of` | The three to six main materials or parts; for people and customs, `null` |
| `price` | `{"scrip": number, "per": "each", "why": "short"}` or `null` |
| `choice` | What you give up by choosing it instead of the other one |
| `goes_wrong` | How it fails, or what trouble it brings |
| `in_play` | One thing a player could do with it, starting from this alone |
| `ties` | Up to four names of real entries in our documents, or ids in your own file |
| `doubt` | What you are least sure of |
| `pick` | `true` for your five best, otherwise `false` |
| `more` | An object with anything your area needs, or `{}` |

A person is an adult. For a person, `since` is the birth year, `kind` is their work, and `more` has `age`, `from`, `home`, `wants`, `owes`, `voice` (one line they might say). For a moment in history, `since` is its year, and `more` has `needs` (what must already be true), `pushes` (what changes, up or down), `if_not` (what happens instead) and `odds` (a rough chance from 0 to 1).
