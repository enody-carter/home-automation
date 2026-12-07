# Occupancy lighting for Home Assistant: how it works and how to set it up

Lights follow the people in a home. Rooms turn on when someone walks in, dim
to a "just left" state, then go off. Switches, the phone dashboard and
schedules don't fight the sensors. They hold a room on or off for a while, or
pick its scene, and then hand it back to the sensors.

Everything specific to one home goes in a single file, `home.yaml`. The rest
of the repository is the same for every home.

## The idea

Each room runs the same pipeline. Every stage writes one Home Assistant
helper, and only the last stage touches lights.

```
 sensors ──► 1 sense ────────► sensed    none · recent · active ───┐
                                                                    ├─► 4 determine ─► occupancy ─► 5 apply ─► scene or off
 switches, dashboard,                                               │      none · secondary · recent · active
 voice ───► 3 manual ────────► manual    expired · none · active ──┘
                  └──────────► scene     relax · bright · …  ◄── schedules
```

| Stage | Writes | Rule |
|:--|:--|:--|
| 1 sense | `<room>_occupancy_sensed` | **active** while the room's sense condition holds, then **recent** for a cooldown, then **none** |
| 3 manual | `<room>_occupancy_manual` | a switch press holds the room on (**active**) or off (**none**). After a timeout it goes back to **expired**, which means automatic |
| 4 determine | `<room>_occupancy` | a hold wins, then sensing, then the room's *secondary* condition, else **none** |
| 5 apply | the lights | activates `scene.<room>_<scene>` for active, recent or secondary, and turns the room's light group off for none |

Two more helpers per room: `<room>_active_scene`, the scene the room uses
when lit, and `<room>_sensing_enabled`, a switch that makes the room ignore
its sensors.

### Why it is split up this way

- **One writer for the lights.** A switch never turns a lamp on. It says "hold
  this room on", and stage 5 decides what that means. Nothing overwrites
  anything else, and every light change can be traced back to a helper's
  state.
- **Inputs are events, not devices.** Switches fire an `occupancy_manual` event:

  ```yaml
  event: occupancy_manual
  event_data:
    action: on        # on · off · expire · scene_next · scene_previous
    rooms: [living_room, kitchen]
  ```

  A Hue dimmer, a dashboard button, a voice intent or a lamp's own touch
  control can all fire it. Adding a new kind of input doesn't change any room.
- **Scenes are plain scene entities.** Stage 5 calls `scene.turn_on`, so the
  scenes can come from Hue, from Enody, or be defined in Home Assistant.
- **Every state is visible.** All of the layers are ordinary helpers, so
  the dashboard's System view shows each room's sensed, manual and final
  occupancy and its scene, live.
- **Schedules only pick scenes.** A time-of-day rotation writes
  `<room>_active_scene`. If the room is lit, the scene changes. If not, it
  is used next time.

### Secondary occupancy

Sometimes a room should be softly lit while nobody is in it, such as the
kitchen while the living room next to it is in use. A room's `secondary`
condition gives it a fourth state between recent and none with its own scene.

## What is in the repository

```
blueprints/automation/home_automation/   the pipeline: one blueprint per stage, plus input adapters
packages/home_automation.yaml            room_toggle and room_scene scripts for dashboards and voice
custom_templates/home_automation.jinja   the one-line room status shown on dashboard tiles
generate.py                              home.yaml ➜ Home Assistant config and dashboard
example/                                 an example home.yaml and configuration.yaml
tests/                                   boots Home Assistant on a test home and drives it
```

`generate.py` writes about 130 lines of configuration per room, so a room is
about 15 lines of `home.yaml`.

## Setting it up

You need Home Assistant 2024.10 or later (this was tested on 2026.9.4), write
access to its config folder (Samba share, SSH, or the File Editor add-on), and
[uv](https://docs.astral.sh/uv/) on the machine where you run `generate.py`.

### 1. Get the repository

```bash
git clone <this repository> home_automation
```

### 2. Let Home Assistant load packages and the dashboard

Add to `configuration.yaml` (the full file is in `example/configuration.yaml`):

```yaml
homeassistant:
  packages: !include_dir_named packages

lovelace:
  dashboards:
    home-control:
      mode: yaml
      filename: dashboards/home_automation/dashboard.yaml
      title: Home
      icon: mdi:home
      show_in_sidebar: true
```

If you already have a `packages:` line, keep it, as long as it loads the
`packages/` folder including subfolders.

### 3. Describe the home

Copy `example/home.yaml` into the config folder and edit it. A room needs a
name, its lights, its scene names and, optionally, how it is sensed:

```yaml
rooms:
  living_room:
    name: Living Room
    icon: mdi:sofa
    lights:
      light.floor_lamp: Floor lamp
      light.sofa_strip: Sofa strip
    scenes: [relax, bright, movie, dim]
    sensing:
      entities:
        binary_sensor.living_room_motion: Motion
        media_player.living_room_tv: TV
      condition: >
        {{ is_state('binary_sensor.living_room_motion', 'on')
           or is_state('media_player.living_room_tv', 'playing') }}
      cooldown: {minutes: 10}
```

- **lights**: the room's lights. They become the light group `light.<name>_lights`.
- **scenes**: the scene names for the room, in the order a dimmer's up and
  down buttons step through them. The first one is the default.
- **sensing.entities**: whenever one of these changes, the room is re-read.
  Without a `condition`, the room counts as occupied while any of them is `on`.
- **sensing.condition**: a template that decides. Use it to combine sensors,
  or to light a room by presence only when it is dark.
- **hold**: how long a switch holds the room, `on_for` and `off_for`. The default is 8 hours.
- **secondary**: `when` (a template), `entities` (the entities it reads), and `scene`.
- **sensors** and **dashboard_sections**: extras that only appear on the dashboard.

Switches go under `inputs:`. Each one names an adapter blueprint, the device,
and the rooms it controls.

### 4. Make the scenes

Each scene name in a room needs a scene entity named
`scene.<room id>_<scene name>`, such as `scene.living_room_relax`. Create them
wherever your lights live:

- **Hue:** name the scene in the Hue app after the scene name, in the Hue room
  that matches the room. Home Assistant creates `scene.<hue room>_<scene>`.
  If the Hue room name differs, set `scene_prefix:` on the room.
- **Home Assistant:** Settings › Automations & scenes › Scenes, with the
  entity ID set to `scene.<room id>_<scene name>`.

A scene name without a scene entity only logs a warning when it is applied,
and the lights stay as they were.

### 5. Generate

```bash
uv run home_automation/generate.py /config/home.yaml
```

This copies the blueprints, the shared package and the template macro into
the config folder, then writes `packages/generated/` and
`dashboards/home_automation/`. Run it again after every change to `home.yaml`.
Generated files are rewritten, and the files of a removed room are deleted.
Don't edit generated files by hand: change `home.yaml` and rerun.
`--check` validates `home.yaml` without writing anything.

### 6. Restart and check

Restart Home Assistant (Developer tools › YAML › Check configuration first).
Then open the **Home** dashboard:

- **Home**: one tile per room. Tap to open it, tap the icon to toggle it. A
  "Held rooms" section lists every room a switch or the dashboard is holding,
  and a tap hands it back.
- **Room views**: Auto / On / Off, the scene buttons, the room's sensors, its
  lights one by one, and a switch to turn sensing off.
- **System**: the pipeline table, the sensing switches, and recent activity.

Walk into a room: its row in the System table should go sensed **active**, then
occupancy **active**, and its lights should take the scene.

## Adding an input

To use a new switch type, copy `zha_hue_dimmer.yaml`, change its trigger to
the new device's event, and fire `occupancy_manual` with one of the five
actions. Add the adapter's name to `INPUT_BLUEPRINTS` in `generate.py`. To
call it from anywhere else (an app, a voice assistant, another automation),
use the scripts:

```yaml
action: script.room_toggle          # hold on if off, off if on
data: {room: kitchen}

action: script.room_scene           # pick a scene, holding the room on if it was off
data: {room: kitchen, scene: dim}
```

## Testing a change

```bash
uv run tests/run_scenarios.py
```

This boots Home Assistant on `tests/home.yaml` with stand-in lights, then
plays through arrival, cooldown, switch holds and timeouts, scene stepping,
secondary occupancy and turning sensing off. It takes about 15 seconds.
