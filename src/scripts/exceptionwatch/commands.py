"""
Commands for exception watcher.

Usage:
    exwatch.start  - Start watching for exceptions
    exwatch.stop   - Stop watching
    exwatch.check  - Manually check for latest exception
"""
from __future__ import annotations

import sims4.commands
from exceptionwatch.watcher import (
    start_watching,
    stop_watching,
    get_latest_exception,
    parse_exception_file,
)


@sims4.commands.Command('exwatch.start', command_type=sims4.commands.CommandType.Live)
def start_command(_connection=None):
    """Start watching for exceptions."""
    output = sims4.commands.CheatOutput(_connection)
    start_watching()
    output("Exception watcher started")
    return True


@sims4.commands.Command('exwatch.stop', command_type=sims4.commands.CommandType.Live)
def stop_command(_connection=None):
    """Stop watching for exceptions."""
    output = sims4.commands.CheatOutput(_connection)
    stop_watching()
    output("Exception watcher stopped")
    return True


@sims4.commands.Command('exwatch.check', command_type=sims4.commands.CommandType.Live)
def check_command(_connection=None):
    """Check for latest exception."""
    output = sims4.commands.CheatOutput(_connection)

    latest = get_latest_exception()
    if latest is None:
        output("No exception files found")
        return True

    output(f"File: {latest.name}")
    output("-" * 40)

    errors = parse_exception_file(latest)
    if not errors:
        output("No errors parsed")
        return True

    for i, err in enumerate(errors[:5]):  # Show first 5 errors
        output(f"[{i+1}] {err.get('module', 'Unknown')}")
        msg = err.get('message', '')
        if msg:
            output(f"    {msg[:80]}")
        # Show last traceback entry (most relevant)
        tb = err.get('traceback', [])
        if tb:
            output(f"    {tb[-1][:80]}")
        output("")

    if len(errors) > 5:
        output(f"... and {len(errors) - 5} more errors")

    return True
