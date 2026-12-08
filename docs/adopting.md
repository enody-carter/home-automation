# Adopting it in a home

Setting up a home takes six steps: load packages, describe the rooms in
`home.yaml`, make a scene per scene name, run `generate.py`, restart, and walk
into a room. For what each part does, see [how-it-works.md](how-it-works.md).

You need:

- Home Assistant 2024.10 or later (tested on 2026.9.4)
- write access to its config folder, through Samba, SSH or the File Editor add-on
- [uv](https://docs.astral.sh/uv/) on the machine that runs `generate.py`

## 1. Get the package

```bash
git clone <this repository> home_automation
```

## 2. Load packages and the dashboard

Add this to `configuration.yaml`. The full file is in
[example/configuration.yaml](../example/configuration.yaml).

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
`packages/` folder including its subfolders.

## 3. Describe the home

Copy [example/home.yaml](../example/home.yaml) into the config folder and edit
it. Each room lists its lights, its scene names, and how it is sensed:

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

The room keys:

| Key | Required | What it does |
| --- | --- | --- |
| `name`, `icon` | no | dashboard name and icon. The name defaults to the room ID in title case; the light group becomes `light.<name>_lights` |
| `lights` | yes | entity: label for each light in the room |
| `scenes` | yes | the room's scene names. Dimmer up and down step through them in this order, and the first is the default |
| `scene_prefix` | no | where the scene entities live, `scene.<room id>_` by default |
| `sensing.entities` | no | entity: label. Any change to one makes the room read its sensors again |
| `sensing.condition` | no | template that is true while the room is in use. Without it, the room counts as in use while any of the `entities` is `on` |
| `sensing.cooldown` | no | how long the room stays recent before it counts as empty, 5 minutes by default |
| `hold.on_for`, `hold.off_for` | no | how long a switch holds the room on or off, 8 hours each by default |
| `secondary.when`, `.entities`, `.scene` | no | a softly lit state for when a neighbouring room is in use; see [secondary occupancy](how-it-works.md#secondary-occupancy-and-adjacent-rooms) |
| `sensors` | no | extra tiles on the room's dashboard view, such as light level or temperature |
| `dashboard_sections` | no | extra sections in Home Assistant's own card format, added to the room's view |

At the top level, `home:` sets the ID prefix, the dashboard title and URL, the
people shown as badges, and a weather entity. `scenes:` gives scene names
dashboard labels and icons. `inputs:` lists switches:

```yaml
inputs:
  - name: Living room dimmer
    blueprint: zha_hue_dimmer
    device_id: 0123456789abcdef0123456789abcdef   # Settings › Devices › the switch, from the URL
    rooms: [living_room, kitchen]
```

## 4. Make the scenes

Each scene name needs a scene entity `scene.<room id>_<scene name>`, such as
`scene.living_room_relax`. Create the scenes wherever your lights live:

- **Hue:** name a scene after the scene name in the Hue room that matches the
  room. Home Assistant creates `scene.<hue room>_<scene>`. If the Hue room has
  a different name, set `scene_prefix:` on the room.
- **Home Assistant:** create the scene under Settings › Automations & scenes ›
  Scenes, with the entity ID `scene.<room id>_<scene name>`. This works for
  any lights, Enody's included.

If a scene name has no scene entity, applying it only logs a warning and the
lights stay as they were.

## 5. Generate

```bash
uv run home_automation/generate.py /config/home.yaml
```

This copies the blueprints, the shared package and the template macro into
the config folder. It then writes `packages/generated/` and
`dashboards/home_automation/`.

Run it again after every change to `home.yaml`, and after pulling a new
version of the package. It rewrites the generated files and deletes the files
of any room you removed. Don't edit generated files by hand: change
`home.yaml` and rerun. To check `home.yaml` without writing anything, add
`--check`.

## 6. Restart and walk in

Run Developer tools › YAML › Check configuration, restart Home Assistant, and
open the **Home** dashboard:

- **Home** has a tile per room: tap it to open the room, or tap its icon to
  toggle the room. "Held rooms" lists the rooms a switch or the dashboard is
  holding, and tapping one hands it back to automatic.
- **Room views** have Auto / On / Off, scene buttons, the room's sensors, each
  of its lights, and a switch that turns its sensing off.
- **System** shows the pipeline table, the sensing switches and recent
  activity.

Walk into a room. In the System view, its row should go sensed **active** and
then occupancy **active**, and its lights should take the scene.

## Adding an input

To support a new switch type, copy
[zha_hue_dimmer.yaml](../blueprints/automation/home_automation/zha_hue_dimmer.yaml)
and change its trigger to that device's event. Have it fire `occupancy_manual`
with one of `on`, `off`, `expire`, `scene_next` or `scene_previous`, then add
its name to `INPUT_BLUEPRINTS` in `generate.py`.

Anything that isn't a switch, such as an app, a voice assistant or another
automation, calls the shared scripts:

```yaml
action: script.room_toggle    # hold on if off, off if on
data: {room: kitchen}

action: script.room_scene     # pick a scene, holding the room on if it was off
data: {room: kitchen, scene: dim}
```

## Adding a schedule

A schedule only writes `<room>_active_scene`, and the apply stage does the
rest. Put schedules in your own automations, outside `packages/generated/`:

```yaml
- id: living_room_evening
  alias: Living room evening scene
  triggers:
    - trigger: time
      at: "20:00:00"
  actions:
    - action: input_select.select_option
      target:
        entity_id: input_select.living_room_active_scene
      data:
        option: relax
```

## Testing a change

```bash
uv run tests/run_scenarios.py
```

This boots Home Assistant on [tests/home.yaml](../tests/home.yaml) with
stand-in lights and plays through 11 scenarios: arrival, cooldown, switch holds
and timeouts, scene stepping, secondary occupancy, and turning sensing off. It
takes about 15 seconds.
