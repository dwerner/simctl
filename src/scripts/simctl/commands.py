"""
Cheat commands for starting/stopping the sim control server.

Usage in game console:
    simctl.start      - Start the TCP server
    simctl.stop       - Stop the server
    simctl.status     - Check server status
"""
from __future__ import annotations

import sims4.commands

# Alarm handle for polling - kept here since it's tied to the stable module
_alarm_handle = None
_current_zone_id = None  # Track zone changes


def _get_server():
    """Lazy import to support hot-reload."""
    from simctl.simctl_server import get_server
    return get_server()


def _get_handlers():
    """Lazy import to support hot-reload."""
    from simctl.handlers import HANDLERS
    return HANDLERS


def _init_events():
    """Initialize event hooks."""
    from simctl.events import init_event_hooks
    return init_event_hooks()


def _cleanup_events():
    """Clean up event hooks."""
    from simctl.events import cleanup_event_hooks
    cleanup_event_hooks()


def _show_notification(title: str, message: str) -> None:
    """Show an in-game notification."""
    try:
        import services
        from ui.ui_dialog_notification import UiDialogNotification
        from sims4.localization import LocalizationHelperTuning

        client = services.client_manager().get_first_client()
        if client is None or client.active_sim_info is None:
            return

        notification = UiDialogNotification.TunableFactory().default(
            client.active_sim_info,
            text=lambda *args: LocalizationHelperTuning.get_raw_text(message),
            title=lambda *args: LocalizationHelperTuning.get_raw_text(title)
        )
        notification.show_dialog()
    except Exception:
        pass


def _poll_callback(_alarm_handle):
    """Alarm callback - polls the server and handles zone changes."""
    global _current_zone_id

    import services

    # Check for zone change
    zone = services.current_zone()
    if zone is not None:
        zone_id = zone.id
        if _current_zone_id is not None and zone_id != _current_zone_id:
            # Zone changed - re-init event hooks
            from simctl.simctl_server import log
            log(f"Zone changed ({_current_zone_id} -> {zone_id}) - re-registering event hooks")
            _init_events()
        _current_zone_id = zone_id

    server = _get_server()
    if server.running:
        server.poll()


def _start_polling():
    """Start the alarm that polls the server."""
    global _alarm_handle

    if _alarm_handle is not None:
        return

    import alarms
    import clock
    import services

    # Use real-time alarm so server keeps running even when game is paused
    interval = clock.interval_in_real_seconds(0.2)
    owner = services.current_zone()

    _alarm_handle = alarms.add_alarm_real_time(
        owner,
        interval,
        _poll_callback,
        repeating=True,
        cross_zone=True
    )


def _stop_polling():
    """Stop the polling alarm."""
    global _alarm_handle

    if _alarm_handle is not None:
        import alarms
        alarms.cancel_alarm(_alarm_handle)
        _alarm_handle = None


@sims4.commands.Command('simctl.start', command_type=sims4.commands.CommandType.Live)
def start_server_command(port: int = 8888, _connection=None):
    """Start the sim control TCP server."""
    output = sims4.commands.CheatOutput(_connection)

    server = _get_server()

    if server.running:
        output(f'Server already running on port {server.port}')
        return True

    server.port = port

    # Register all handlers (fresh import each time)
    for action, handler in _get_handlers().items():
        server.register_handler(action, handler)

    try:
        server.start()
        _start_polling()
        if _init_events():
            output('Event hooks registered')
        output(f'Sim Control server started on 127.0.0.1:{port}')
        _show_notification('Sim Control', f'Server started on port {port}')
        return True
    except Exception as e:
        output(f'Failed to start server: {e}')
        return False


@sims4.commands.Command('simctl.stop', command_type=sims4.commands.CommandType.Live)
def stop_server_command(_connection=None):
    """Stop the sim control server."""
    output = sims4.commands.CheatOutput(_connection)

    server = _get_server()

    if not server.running:
        output('Server is not running')
        return True

    _cleanup_events()
    _stop_polling()
    server.stop()
    output('Server stopped')
    _show_notification('Sim Control', 'Server stopped')
    return True


@sims4.commands.Command('simctl.status', command_type=sims4.commands.CommandType.Live)
def status_command(_connection=None):
    """Check server status."""
    output = sims4.commands.CheatOutput(_connection)

    server = _get_server()

    if server.running:
        output(f'Server running on 127.0.0.1:{server.port}')
        output(f'Registered handlers: {", ".join(server.handlers.keys())}')
    else:
        output('Server is not running')
        output('Start with: simctl.start')

    return True


@sims4.commands.Command('simctl.help', command_type=sims4.commands.CommandType.Live)
def help_command(_connection=None):
    """Show available actions."""
    output = sims4.commands.CheatOutput(_connection)

    output('Sim Control Server - Available Actions:')
    output('')
    output('Query:')
    output('  ping              - Test connection')
    output('  get_sims          - List all sims')
    output('  get_active_sim    - Get selected sim info')
    output('  get_lot_objects   - List objects (limit: N)')
    output('  get_needs         - Get sim needs/motives')
    output('')
    output('Actions:')
    output('  say               - Show notification (message, title)')
    output('  set_active_sim    - Switch sim (sim_id)')
    output('  push_interaction  - Queue interaction')

    return True
