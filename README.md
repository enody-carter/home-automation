# home_automation

Occupancy lighting for Home Assistant. Lights follow the people in a home:
sensors decide when a room is in use, and switches, dashboards and schedules
hold or tune a room for a while, then hand it back. One `home.yaml` describes
a home, and the rest is the same for every home.

![Sensors, switches and schedules feed the sense, manual and scene helpers; determine combines them; only apply touches the lights](docs/pipeline.svg)

Each room runs the same four stages. **Sense** reads its sensors. **Manual**
records a switch hold. **Determine** combines the two. **Apply**, the only
stage that touches lights, turns on the matching scene or turns the room off.
[docs/how-it-works.md](docs/how-it-works.md) explains each stage and why the
work is split this way.

## Examples

### A room that follows motion and the TV

```yaml
# home.yaml
rooms:
  living_room:
    name: Living Room
    lights:
      light.floor_lamp: Floor lamp
      light.sofa_strip: Sofa strip
    scenes: [relax, bright, movie, dim]       # scene.living_room_relax, …
    sensing:
      entities:
        binary_sensor.living_room_motion: Motion
        media_player.living_room_tv: TV
      condition: >
        {{ is_state('binary_sensor.living_room_motion', 'on')
           or is_state('media_player.living_room_tv', 'playing') }}
      cooldown: {minutes: 10}                 # "just left" lasts 10 minutes
```

Walk in and the room takes `scene.living_room_relax`. Sit still through a film
and the TV keeps it lit. Leave and it stays at the same scene for ten minutes,
then turns off.

### A kitchen that glows while the living room is in use

```yaml
  kitchen:
    lights:
      light.kitchen_counter: Counter
    scenes: [bright, relax, dim]
    sensing:
      entities:
        binary_sensor.kitchen_motion: Motion
    secondary:
      when: "{{ is_state('input_select.living_room_occupancy', 'active') }}"
      entities: [input_select.living_room_occupancy]
      scene: dim
```

The kitchen is **secondary** whenever the living room is in use and nobody is
in the kitchen, so it sits at `dim` instead of dark. Walk in and it brightens;
walk out and it falls back to dim, not off.
[Secondary occupancy](docs/how-it-works.md#secondary-occupancy-and-adjacent-rooms)
covers adjacent rooms, hallways, and how to keep two rooms from holding each
other on.

### A dimmer that controls two rooms

```yaml
inputs:
  - name: Living room dimmer
    blueprint: zha_hue_dimmer
    device_id: 0123456789abcdef0123456789abcdef
    rooms: [living_room, kitchen]
```

On and off hold both rooms on or off for up to 8 hours, whatever the sensors
say. Holding either button hands the rooms back to automatic, and up and down
step through the scenes.

### Any other input: one event

A voice intent, an app or a lamp's own touch control doesn't need a new room
setup. It fires the same event a switch does:

```yaml
- event: occupancy_manual
  event_data:
    action: "off"            # on · off · expire · scene_next · scene_previous
    rooms: [bedroom]
```

Dashboards and voice assistants can also call the shared scripts:

```yaml
- action: script.room_scene  # pick a scene, holding the room on if it was off
  data: {room: kitchen, scene: dim}
```

### A schedule that changes the scene, not the lights

```yaml
- alias: Living room evening scene
  triggers:
    - trigger: time
      at: "20:00:00"
  actions:
    - action: input_select.select_option
      target: {entity_id: input_select.living_room_active_scene}
      data: {option: relax}
```

If the room is lit at 20:00, it switches to `relax`. If not, it uses `relax`
the next time someone walks in.

## Adopting

Point Home Assistant at the generated packages, describe the home, and
generate:

```bash
git clone <this repository> home_automation
cp home_automation/example/home.yaml /config/home.yaml    # then edit it
uv run home_automation/generate.py /config/home.yaml
```

`configuration.yaml` needs `packages: !include_dir_named packages` and the
dashboard entry from
[example/configuration.yaml](example/configuration.yaml). Each scene name
needs a scene entity such as `scene.living_room_relax`. Restart Home Assistant
and walk into a room.

[docs/adopting.md](docs/adopting.md) walks through each step, lists every key
`home.yaml` takes, and covers adding new switch types and schedules.

## Development

```bash
uv run generate.py example/home.yaml --check   # validate a home.yaml
uv run tests/run_scenarios.py                  # boot Home Assistant on a test home and drive it
```

Pulled out of a home configuration that has run since 2022. Tested on Home
Assistant 2026.9.4; needs 2024.10 or later.
