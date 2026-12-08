# How it works

Lights follow the people in a home. Sensors decide when a room is in use.
Switches, a phone dashboard and schedules hold a room on or off for a while,
or pick its scene, and then hand it back to the sensors. One file,
`home.yaml`, describes a home, and the rest of the package is the same for
every home. The package has run in a real apartment since 2022 and is tested
on Home Assistant 2026.9.4.

## How a room decides

![Sensors, switches and schedules feed the sense, manual and scene helpers; determine combines them; only apply touches the lights](pipeline.svg)

Sensors and switches never reach a lamp directly. They update helpers, the
determine stage combines them, and only the apply stage sets the lights.

## The stages

Each stage is one Home Assistant blueprint and writes one helper per room.
Only the last stage changes lights.

| Stage | Writes | Rule |
| --- | --- | --- |
| 1 Sense | `<room>_occupancy_sensed` | **active** while the room's sense condition holds, then **recent** for a cooldown, then **none** |
| 2 Manual | `<room>_occupancy_manual` | a switch press holds the room on (**active**) or off (**none**). After a timeout it goes back to **expired**, which means automatic |
| 3 Determine | `<room>_occupancy` | a hold wins, then sensing, then the room's secondary condition, else **none** |
| 4 Apply | the room's lights | activates `scene.<room>_<scene>` for active, recent or secondary, and turns the room's light group off for none |

Each room has two more helpers. `<room>_active_scene` holds the scene the
room uses when it is lit. `<room>_sensing_enabled` makes the room ignore its
sensors.

The determine stage decides in this order, and the first rule that matches
wins:

| Manual | Sensed (if sensing is on) | Secondary condition | Occupancy | Lights |
| --- | --- | --- | --- | --- |
| active (held on) | any | any | active | active scene |
| none (held off) | any | any | none | off |
| expired (auto) | active | any | active | active scene |
| expired | recent | any | recent | active scene |
| expired | none | true | secondary | secondary scene |
| expired | none | false | none | off |

## Secondary occupancy and adjacent rooms

Secondary occupancy is a fourth state, between recent and none. A room is
secondary when nobody is sensed in it, nobody is holding it, and its
`secondary.when` template is true. A secondary room shows its own scene,
usually a dim one.

Rooms that open into each other are the main use. When the living room is in
use, the kitchen across from it shouldn't be a black hole. It should glow
enough to look into and walk through:

```yaml
kitchen:
  scenes: [bright, relax, dim]
  secondary:
    when: "{{ is_state('input_select.living_room_occupancy', 'active') }}"
    entities: [input_select.living_room_occupancy]
    scene: dim
```

When the living room goes active, the kitchen goes **secondary** and takes
`scene.kitchen_dim`. If someone then walks into the kitchen, its own sensing
wins and it goes **active** at its active scene. When they leave, it cools down
through **recent** and settles back at **secondary**, not off, for as long as
the living room is in use. Once the living room empties, the kitchen goes
**none** and turns off.

A hallway between several rooms can follow any of them:

```yaml
hallway:
  scenes: [bright, dim]
  secondary:
    when: >
      {{ is_state('input_select.living_room_occupancy', 'active')
         or is_state('input_select.bedroom_occupancy', 'active') }}
    entities:
      - input_select.living_room_occupancy
      - input_select.bedroom_occupancy
    scene: dim
```

What to know when you write one:

- **`entities` must list everything `when` reads.** The determine stage only
  runs when something changes. A change to a listed entity makes the room
  decide again. An entity left out of the list is only noticed the next time
  the room's own sensors or switches change. `generate.py --check` refuses a
  `when` with no `entities`.
- **Read other rooms' `active` (or `recent`), never their `secondary`.** If
  the kitchen is secondary while the living room is secondary, and the living
  room is secondary while the kitchen is, then once both are lit neither one
  ever lets go. Keying on `active` keeps the dependency one way: real presence
  in one room lights its neighbours, and a neighbour's glow lights nothing.
- **A hold beats secondary.** A room held off stays off even while its
  neighbour is in use. A room held on is active.
- **Sensing off does not turn secondary off.** With `<room>_sensing_enabled`
  off, the room ignores its own sensors but still follows its secondary
  condition.
- **The secondary scene must be one of the room's scenes,** so its scene
  entity exists. `generate.py --check` enforces this.
- **`when` is any template.** Adjacency is the common case, but a room can
  also be secondary for other reasons, such as while the TV in the next room
  is playing, or after sunset while anyone is home.

## Why it is split this way

- **One writer for the lights.** A switch never turns a lamp on. It says
  "hold this room on", and the apply stage decides what that means. Nothing
  overwrites anything else, and every light change traces back to a helper's
  state.
- **Inputs are events, not devices.** Every input fires the same event, so a
  new kind of switch, a voice intent or a lamp's own touch control doesn't
  change any room:

  ```yaml
  event: occupancy_manual
  event_data:
    action: "on"      # on · off · expire · scene_next · scene_previous (quoted: YAML reads a bare on as true)
    rooms: [living_room, kitchen]
  ```

- **Scenes are plain scene entities.** The apply stage calls `scene.turn_on`,
  so a scene can come from Hue, from Enody, or from Home Assistant itself.
- **Every state is visible.** The layers are ordinary helpers, so the
  dashboard's System view shows each room's sensed, manual and final
  occupancy and its scene, live.
- **Schedules only pick scenes.** A time-of-day rotation writes
  `<room>_active_scene`. If the room is lit, the scene changes. If not, the
  new scene is used the next time the room lights up.

## What is in the package

A room is about 15 lines of `home.yaml`. `generate.py` turns it into about 130
lines of Home Assistant configuration plus a dashboard view.

| Path | What it holds |
| --- | --- |
| `blueprints/automation/home_automation/` | the pipeline, one blueprint per stage, plus a Hue dimmer input adapter |
| `packages/home_automation.yaml` | `room_toggle` and `room_scene` scripts for dashboards and voice |
| `custom_templates/home_automation.jinja` | the one-line room status shown on dashboard tiles |
| `generate.py` | turns `home.yaml` into Home Assistant config and a dashboard |
| `example/` | an example three-room `home.yaml` and `configuration.yaml` |
| `tests/` | boots Home Assistant on a test home and drives it through 11 scenarios |

To set it up in a home, see [adopting.md](adopting.md).
