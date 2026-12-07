# home_automation

Occupancy lighting for Home Assistant. Lights follow the people in a home:
sensors decide when a room is in use, and switches, dashboards and schedules
hold or tune a room for a while, then hand it back. Each home is described
in one `home.yaml`, and the rest is shared.

```bash
uv run generate.py /config/home.yaml     # build the config and dashboard into /config
uv run tests/run_scenarios.py            # boot Home Assistant on a test home and drive it
```

- [docs/guide.md](docs/guide.md): how it works and how to set it up
- [example/home.yaml](example/home.yaml): a three-room example home
- [blueprints/automation/home_automation/](blueprints/automation/home_automation): the pipeline, one blueprint per stage

Pulled out of a home configuration that has run since 2022. Tested on Home
Assistant 2026.9.4; needs 2024.10 or later.
