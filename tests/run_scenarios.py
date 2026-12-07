#!/usr/bin/env python3
# /// script
# requires-python = ">=3.14"
# dependencies = ["homeassistant==2026.9.4", "pyyaml>=6"]
# ///
"""Boots a real Home Assistant on the generated test home and drives it.

    uv run tests/run_scenarios.py

Sensors are faked by setting their states; lights are template lights backed
by input_booleans, so a scene or light.turn_off shows up as a state change.
"""
from __future__ import annotations

import asyncio
import logging
import os
import pathlib
import sys
import tempfile
import time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import generate  # noqa: E402

LAMPS = {"lamp_a": "Lamp A", "lamp_b": "Lamp B"}
SCENES = {"living_room_relax": "lamp_a", "living_room_bright": "lamp_a",
          "kitchen_bright": "lamp_b", "kitchen_dim": "lamp_b"}


def write_config(config: pathlib.Path):
    lights = "\n".join(f"""      - name: {name}
        unique_id: {key}
        state: "{{{{ is_state('input_boolean.{key}', 'on') }}}}"
        turn_on: {{action: input_boolean.turn_on, target: {{entity_id: input_boolean.{key}}}}}
        turn_off: {{action: input_boolean.turn_off, target: {{entity_id: input_boolean.{key}}}}}"""
                       for key, name in LAMPS.items())
    scenes = "\n".join(f"""  - name: {scene}
    entities:
      light.{lamp}: "on\"""" for scene, lamp in SCENES.items())
    (config / "configuration.yaml").write_text(f"""
homeassistant:
  name: Test
  packages: !include_dir_named packages
input_boolean:
{chr(10).join(f"  {k}:" for k in LAMPS)}
template:
  - light:
{lights}
scene:
{scenes}
""")


class Failed(Exception):
    pass


async def run(config: pathlib.Path) -> list[str]:
    from homeassistant import bootstrap
    from homeassistant import config as conf_util, config_entries, core, loader
    from homeassistant.core_config import async_process_ha_core_config
    from homeassistant.setup import async_setup_component

    # Only the integrations the occupancy setup uses: a full bootstrap would
    # also start the frontend, the recorder and the rest of default_config.
    hass = core.HomeAssistant(str(config))
    loader.async_setup(hass)
    cfg = await conf_util.async_hass_config_yaml(hass)     # merges the packages
    hass.config_entries = config_entries.ConfigEntries(hass, cfg)
    await loader.async_get_custom_components(hass)
    if not await bootstrap.async_load_base_functionality(hass):
        raise Failed("Home Assistant registries did not load")
    for domain in bootstrap.CORE_INTEGRATIONS:
        await async_setup_component(hass, domain, cfg)
    await async_process_ha_core_config(hass, cfg.get("homeassistant", {}))
    for domain in ["input_boolean", "input_select", "template", "group", "light", "scene", "script", "automation"]:
        if not await async_setup_component(hass, domain, cfg):
            raise Failed(f"{domain} did not set up")
    await hass.async_start()
    await asyncio.sleep(0.5)
    results = []

    if os.environ.get("TRACE"):                             # TRACE=1 prints the living room's states
        t0 = time.monotonic()

        def show(event):
            entity, new = event.data["entity_id"], event.data["new_state"]
            if entity.startswith(("input_select.living", "binary_sensor.living", "light.lamp_a", "media_player")):
                print(f"    {time.monotonic() - t0:6.2f} {entity} -> {new.state if new else None}", flush=True)
        hass.bus.async_listen("state_changed", show)

    def state(entity):
        s = hass.states.get(entity)
        return s.state if s else None

    async def settle(seconds=0.2):
        # plain sleep: async_block_till_done would also wait out every
        # running delay, such as an 8 hour hold
        await asyncio.sleep(seconds)

    async def wait_for(entity, value, timeout=5.0):
        for _ in range(int(timeout / 0.1)):
            if state(entity) == value:
                return
            await settle(0.1)
        raise Failed(f"{entity} is {state(entity)!r}, expected {value!r}")

    async def check(name, coro):
        try:
            await coro
            results.append(f"ok    {name}")
        except Exception as e:  # noqa: BLE001 -- report it and go on to the next scenario
            results.append(f"FAIL  {name}: {type(e).__name__}: {e}")
        print(results[-1], flush=True)

    def set_state(entity, value):
        hass.states.async_set(entity, value)

    def dimmer(button, press="press"):
        hass.bus.async_fire("zha_event", {"device_id": "dimmer0001",
                                          "args": {"button": button, "press_type": press}})

    occ = "input_select.living_room_occupancy"
    sensed = "input_select.living_room_occupancy_sensed"
    manual = "input_select.living_room_occupancy_manual"

    # every automation loaded from its blueprint
    async def loaded():
        bad = [s.entity_id for s in hass.states.async_all("automation") if s.state != "on"]
        count = len(hass.states.async_all("automation"))
        if bad or count != 17:
            raise Failed(f"{count} automations, not on: {bad}")
    await check("17 automations load from the blueprints", loaded())

    async def motion_on():
        set_state("binary_sensor.living_motion", "on")
        await wait_for(sensed, "active")
        await wait_for(occ, "active")
        await wait_for("light.lamp_a", "on")
    await check("motion: sensed active, occupancy active, scene on", motion_on())

    async def secondary():
        await wait_for("input_select.kitchen_occupancy", "secondary")
        await wait_for("light.lamp_b", "on")
    await check("kitchen goes secondary while the living room is active", secondary())

    async def cooldown_holds():
        set_state("binary_sensor.living_motion", "off")
        await wait_for(sensed, "recent")
        await wait_for(occ, "recent")
        set_state("media_player.living_tv", "idle")       # an unrelated reading mid-cooldown
        await settle(0.5)
        if state(sensed) != "recent":
            raise Failed(f"a second sensor cut the cooldown short: sensed is {state(sensed)}")
        await wait_for(sensed, "none", 4)
        await wait_for(occ, "none")
        await wait_for("light.lamp_a", "off")
    await check("no motion: recent for the cooldown, then none, lights off", cooldown_holds())

    async def kitchen_back():
        await wait_for("input_select.kitchen_occupancy", "none")
        await wait_for("light.lamp_b", "off")
    await check("kitchen leaves secondary with the living room", kitchen_back())

    async def held_off():
        set_state("binary_sensor.living_motion", "on")
        await wait_for(occ, "active")
        dimmer("off")
        await wait_for(manual, "none")
        await wait_for(occ, "none")
        await wait_for("light.lamp_a", "off")
        await wait_for("input_select.kitchen_occupancy_manual", "none")   # the dimmer has two rooms
    await check("dimmer off holds both its rooms off despite motion", held_off())

    async def expire():
        dimmer("off", "hold")
        await wait_for(manual, "expired")
        await wait_for(occ, "active")
        await wait_for("light.lamp_a", "on")
    await check("holding off hands back to sensing", expire())

    async def scene_step():
        dimmer("up")
        await wait_for("input_select.living_room_active_scene", "bright")
        dimmer("down")
        await wait_for("input_select.living_room_active_scene", "relax")
    await check("up and down step the scene", scene_step())

    async def sensing_off():
        await hass.services.async_call("input_boolean", "turn_off",
                                       {"entity_id": "input_boolean.living_room_sensing_enabled"}, blocking=True)
        await wait_for(occ, "none")
        await wait_for("light.lamp_a", "off")
        await hass.services.async_call("input_boolean", "turn_on",
                                       {"entity_id": "input_boolean.living_room_sensing_enabled"}, blocking=True)
        await wait_for(occ, "active")
    await check("switching sensing off re-decides the room at once", sensing_off())

    async def hold_timeout():
        set_state("binary_sensor.living_motion", "off")
        await wait_for(occ, "none", 5)
        await hass.services.async_call("script", "room_toggle", {"room": "living_room"}, blocking=True)
        await wait_for(manual, "active")
        await wait_for("light.lamp_a", "on")
        await wait_for(manual, "expired", 4)               # on_for: 2 seconds
        await wait_for(occ, "none")
        await wait_for("light.lamp_a", "off")
    await check("dashboard toggle holds on, then times out to automatic", hold_timeout())

    async def scene_script():
        await hass.services.async_call("script", "room_scene", {"room": "kitchen", "scene": "dim"}, blocking=True)
        await wait_for("input_select.kitchen_active_scene", "dim")
        await wait_for("input_select.kitchen_occupancy", "active")
        status = hass.states.get("binary_sensor.kitchen_status")
        if not status or status.state != "on" or status.attributes.get("status") != "Dim · held on":
            raise Failed(f"status sensor: {status}")
    await check("room_scene picks a scene and holds the room on; status reads it", scene_script())

    await hass.async_stop()
    return results


def main() -> int:
    logging.basicConfig(level=logging.CRITICAL)
    with tempfile.TemporaryDirectory() as tmp:
        config = pathlib.Path(tmp)
        write_config(config)
        if generate.main([str(REPO / "tests" / "home.yaml"), "--config", str(config)]):
            return 1
        results = asyncio.run(run(config))
    return 1 if any(r.startswith("FAIL") for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
