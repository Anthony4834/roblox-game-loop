# Menu kit

The buttons, cards, windows, movement, icons and words that all our Roblox games share. A game picks colours, icons and words. It never draws its own buttons.

| Path | What it is |
|---|---|
| `src/client/Ui.luau` | Every block |
| `src/client/UiMotion.luau` | Every movement |
| `icons/`, `art/icons.png` | The shared icons, single and packed |
| `art/recipes.md` | The prompts for icons, logos and thumbnails |
| `art/draw.py`, `art/sheet.py` | Draw new icons, then pack them into one picture |
| `gallery/build.py` | Builds a place that shows every block in every state |
| `research.md` | What nine top games do, with sources |

## Start a game

```lua
local Ui = require(script.Parent:WaitForChild("Ui"))
Ui.sheet("rbxassetid://{{asset:art/kit/icons.png}}", Ui.names)
Ui.start({studs = "rbxassetid://{{asset:art/kit/studs.png}}", rays = "rbxassetid://{{asset:art/kit/rays.png}}"}, lessMotion, playSound)
local hud = Ui.root(playerGui, "Hud")
local menus = Ui.root(playerGui, "Menus", true)
```

The game loop copies the two source files and `art/kit/` into every new game. They may be in any game without being listed in its Spec.

## Which block

| For | Block |
|---|---|
| The main action | A tap anywhere. `Ui.button` at the bottom centre only for what a tap doesn't do, such as SIT |
| Menus at the left | `Ui.sides`, at most four, a red dot when something waits |
| Money and stats | `Ui.counter`, top left |
| Progress | `Ui.meter`, words on the bar |
| What to do now | `Ui.goal` |
| A shop for one kind of thing | `Ui.ladder`: every step, its gain and its price |
| Bags, eggs, collections | `Ui.window`, `Ui.grid`, `Ui.card` |
| What an upgrade gives | One value: the new amount. Never "old > new" and never the difference |
| Paid items | `Ui.card` with `wide = true` and `money = "robux"` |
| Settings | `Ui.steps`, `Ui.switch`, or `Ui.option` when there are many |
| A key at an object | `Ui.prompt` |
| News | `Ui.toast` |
| A big reward | `Ui.prize` |
| What came out of an egg, a chest or a wheel | `Ui.reveal` |
| Something that can't be undone | `Ui.ask` |

## Colour

Green buys and goes. Red closes, deletes and warns. Orange is the picked tab. Gray can't be pressed. Purple and navy are the windows. Card colours show rarity: common, uncommon, rare, epic, legendary, mythic, special. Colour never carries meaning alone. A word, picture or lock says it too.

## One menu for each kind of thing

Nobody should have to work out what a menu holds. Snacks, auras, upgrades and eggs are four menus, not four tabs or four cards in a row.

- What is sold gets a stall in the world, with its own sign and colour. Its menu opens when the player steps in front and closes when they leave.
- What the player owns or sets gets a button at the left: pets, heads, rebirth, settings. Four at most.
- A shop lists every step with its price from the start, also the ones that are locked. The far prices are what makes people stay. The list opens at the next step to buy.
- Each menu keeps one colour and one picture: the same on its stall, its button and its title.

## The screen while playing

The player looks at their character and the thing it does. On a phone nothing may stand in the middle.

- Allowed: one thin bar at the top, money at the top left, four small buttons under it, one line of help without a plate.
- No panel, card row, banner or large button that is always there. An offer goes in its menu, with a red dot on the button.
- The main action works with a tap anywhere on the world. The tap is answered where the finger was.
- The lower corners belong to the stick and the jump button.

## Layout

- Design for the phone first. Its usable height is about 265 px, or 337 px for a full window.
- One window at a time. Red X at the top right. Picture breaking out of the top left.
- One idea in a window: a grid, a row, or before and after. One big button at the bottom.
- Let the next card show at the edge, so it's clear that the list scrolls.
- Buttons are at least 48 px. Text is never under 11 px.

## Movement

Movement answers a press or shows a change. Presses take 0.08 s, arrivals 0.24 s, exits 0.12 s. Numbers run to their new value in 0.5 s. Only one thing breathes at a time, and it's the thing to press. Everything has a still version for Less Motion.

## Words

Write what the player gets. Leave out how it works.

- Buttons: one or two words, a verb in capitals. CLAIM, EQUIP, GET DROPPED.
- Titles: one or two words. Shop, Free Gift.
- Cards: name, then the number first. x2.5 Speed, -12 IQ.
- Prices: picture and number. Never "Cost" or "Price".
- Amounts: 7.9K, 1.5M. x2 before the word, +1 for something added.
- Progress: 14/28. Time: 03:53, or 9h 31m, without "remaining".
- Can't do it: gray button, or a short line. NO STOCK. Not enough Wins!
- News: one short sentence. New head!
- Loss: one line, only when something is really lost. Back to 100 IQ.
- Tasks: verb, number, thing. Break 3 walls.

Never write in a menu:

- What the menu is for ("Here you can buy...")
- Internal words: level target, multiplier formula, tier 2 of 5, session, sync, queue
- What the picture, colour or bar already shows
- Promises nobody asked about ("Saved", "Purchase confirmed successfully")
- "Currently", "simply", "unlock your potential", or a joke in place of the price

| Before | After |
|---|---|
| HITS x2.8, IQ GOES BACK TO 100 | x2.8 HITS, BACK TO 100 IQ |
| NEED 7.98K MORE | gray 12K |
| NEXT HEAD AT 50 IQ | dark head with 50 IQ under it |
| HOLE 42% WIDE | WIDER HOLE |
| MAXIMUM DROPPED | MAX |
| This session won't be saved. | Progress won't save! |

The jokes belong in the names of things: Someone Else's Retainer, Toast (Butter Down).

## New art

```
python art/draw.py icon drawn "bee: a round bee pet with crossed eyes"
python art/sheet.py drawn ../../<game>/art/pets/icons.png
```

- One object, one run. Four can run at the same time. Each takes about a minute.
- Look at it at 32 px beside the set. If the object isn't obvious, use a simpler object.
- `sheet.py` prints the names in the order for `Ui.sheet`. A sheet holds 36 icons and is one upload.
- Things that players can own show a rendered picture of their real 3D model on the card (`Ui.pictures`, made as in `iq-every-second/models/pictures`). Never draw the model live in a ViewportFrame: it is jagged and flat, and blurred on a phone. Icons are for ideas: shop, pets, locked, money.
- Logo and thumbnail have their own recipes. `art/example-logo.png` and `art/example-thumbnail.png` are the standard to match.

## Before it ships

1. Build the gallery or the game and look at every window at phone and desktop size.
2. Read each line and ask what is lost without it. Delete it if the answer is nothing.
3. Press every button with a finger, a mouse, a key and a controller.
4. Turn on Less Motion and look again.
