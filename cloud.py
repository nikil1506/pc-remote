"""Google Home support: exposes three Sinric Pro switches that drive this PC.

Sinric Pro is linked to Google Home; this connects out to it, so no ports are opened.
"""
import asyncio
import logging
import threading

FIELDS = ("app_key", "app_secret", "tv_id", "monitors_id", "pc_id")


def handlers(config, switch_to, shutdown_command, sync):
    """The function run for each switch. sync(name, on) updates a switch shown in Google Home."""

    async def run(action, *args):
        try:
            await asyncio.to_thread(action, *args)
            return True
        except Exception:
            logging.exception("Voice command failed")
            return False

    async def tv(on):
        logging.info("Google Home: TV mode %s", on)
        ok = await run(switch_to, config["tv" if on else "monitors"])
        if ok:
            await sync("monitors", not on)
        return ok

    async def monitors(on):
        logging.info("Google Home: monitor mode %s", on)
        if not on:
            return True  # "off" has no obvious meaning here, so leave the screens alone
        ok = await run(switch_to, config["monitors"])
        if ok:
            await sync("tv", False)
        return ok

    async def pc(on):
        logging.info("Google Home: PC %s", on)
        if on:
            await run(shutdown_command, "/a")  # cancels a countdown, if there is one
            return True
        return await run(shutdown_command, "/s", "/t", str(config["shutdown_delay_seconds"]))

    return {"tv": tv, "monitors": monitors, "pc": pc}


async def _connect(config, settings, switch_to, shutdown_command):
    from sinricpro import SinricPro, SinricProConfig, SinricProSwitch

    switches = {name: SinricProSwitch(settings[f"{name}_id"]) for name in ("tv", "monitors", "pc")}

    async def sync(name, on):
        await switches[name].send_power_state_event(on)

    sinric = SinricPro.get_instance()
    for name, handler in handlers(config, switch_to, shutdown_command, sync).items():
        switches[name].on_power_state(handler)
        sinric.add(switches[name])

    loop = asyncio.get_running_loop()
    # Show the PC as "on" whenever it connects.
    sinric.on_connected(lambda: loop.create_task(sync("pc", True)))
    await sinric.begin(SinricProConfig(app_key=settings["app_key"],
                                       app_secret=settings["app_secret"],
                                       local_control=False))
    await asyncio.Event().wait()


def start(config, switch_to, shutdown_command):
    """Run in the background if the Sinric Pro settings are filled in."""
    settings = config.get("sinric", {})
    if not all(settings.get(field) for field in FIELDS):
        logging.info("Google Home not set up (sinric settings in config.json are empty)")
        return

    def run():
        try:
            asyncio.run(_connect(config, settings, switch_to, shutdown_command))
        except Exception:
            logging.exception("Google Home connection stopped")

    threading.Thread(target=run, daemon=True).start()
