# Sim Control - TCP server for external AI control of sims

# Import commands to register @Command decorators
from simctl import commands

_started = False


def _on_zone_load(zone):
    """Called when zone finishes loading."""
    global _started
    from simctl.commands import _get_server, _get_handlers, _start_polling, _init_events, _show_notification
    from simctl.simctl_server import log

    server = _get_server()

    if server.running:
        # Already running - just re-init event hooks for new zone
        log("Zone loaded - server already running, re-registering event hooks")
        _init_events()
        return

    if _started:
        return
    _started = True

    log("Zone loaded - auto-starting server")

    # Register handlers
    for action, handler in _get_handlers().items():
        server.register_handler(action, handler)

    try:
        server.start()
        _start_polling()
        if _init_events():
            log("Event hooks registered")
        log(f"Server started on 127.0.0.1:{server.port}")
        _show_notification("Sim Control", f"Server started on port {server.port}")
    except Exception as e:
        log(f"Auto-start failed: {e}")


# Inject into zone.on_loading_screen_animation_finished
_original_on_loading = None


def _inject():
    global _original_on_loading
    from zone import Zone

    _original_on_loading = Zone.on_loading_screen_animation_finished

    def _hooked_on_loading(self, *args, **kwargs):
        result = _original_on_loading(self, *args, **kwargs)
        _on_zone_load(self)
        return result

    Zone.on_loading_screen_animation_finished = _hooked_on_loading


_inject()
