"""
Cheat commands for starting/stopping the sim control server.

STABLE FILE - Do not add logic here that needs hot-reloading.
All handlers and server logic are in handlers.py and simctl_server.py.

Usage in game console:
    simctl.start      - Start the TCP server
    simctl.stop       - Stop the server
    simctl.status     - Check server status
    simctl.reload     - Hot-reload handlers (no game restart needed)
"""
from __future__ import annotations

import sims4.commands

# Alarm handle for polling - kept here since it's tied to the stable module
_alarm_handle = None


def _get_server():
    """Lazy import to support hot-reload."""
    from simctl.simctl_server import get_server
    return get_server()


def _get_handlers():
    """Lazy import to support hot-reload."""
    from simctl.handlers import HANDLERS
    return HANDLERS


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
    """Alarm callback - polls the server for events."""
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

    interval = clock.interval_in_sim_minutes(0.1)
    owner = services.current_zone()

    _alarm_handle = alarms.add_alarm(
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

    _stop_polling()
    server.stop()
    output('Server stopped')
    _show_notification('Sim Control', 'Server stopped')
    return True


@sims4.commands.Command('simctl.reload', command_type=sims4.commands.CommandType.Live)
def reload_command(_connection=None):
    """Hot-reload handlers without restarting the game."""
    output = sims4.commands.CheatOutput(_connection)

    import importlib

    server = _get_server()
    was_running = server.running
    port = server.port

    # Stop if running
    if was_running:
        _stop_polling()
        server.stop()
        output('Stopped server for reload')

    try:
        # Reload the modules
        import simctl.handlers
        import simctl.simctl_server

        importlib.reload(simctl.simctl_server)
        output('Reloaded: simctl_server')

        importlib.reload(simctl.handlers)
        output('Reloaded: handlers')

        # Restart if it was running
        if was_running:
            server = _get_server()  # Get fresh server instance
            server.port = port

            for action, handler in _get_handlers().items():
                server.register_handler(action, handler)

            server.start()
            _start_polling()
            output(f'Server restarted on port {port}')

        output('Reload complete!')
        return True

    except Exception as e:
        import traceback
        output(f'Reload failed: {e}')
        output(traceback.format_exc())
        return False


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
    output('')
    output('Dev:')
    output('  simctl.reload     - Hot-reload handlers')

    return True
