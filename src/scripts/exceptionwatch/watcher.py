"""
Watches for new lastException files and displays notifications.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

# Track the latest exception file we've seen
_last_seen: Optional[str] = None
_alarm_handle = None


def get_user_data_path() -> Path:
    """Get the Sims 4 user data path."""
    # This file is in the mod, which is in Mods, which is in user-data
    # But at runtime we need to find it differently
    import pathlib
    # Try common locations
    docs = Path.home() / "Documents" / "Electronic Arts" / "The Sims 4"
    if docs.exists():
        return docs
    # Fallback - check where the game thinks it is
    try:
        import paths
        return Path(paths.get_user_dir())
    except Exception:
        pass
    return docs


def get_latest_exception() -> Optional[Path]:
    """Find the most recent lastException file."""
    user_data = get_user_data_path()
    exceptions = list(user_data.glob("lastException*.txt"))
    if not exceptions:
        return None
    return max(exceptions, key=lambda p: p.stat().st_mtime)


def parse_exception_file(filepath: Path) -> list:
    """Parse lastException XML and return list of error dicts."""
    import xml.etree.ElementTree as ET

    errors = []
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()

        # Parse XML
        root = ET.fromstring(content)
        for report in root.findall('report'):
            desync = report.find('desyncdata')
            if desync is not None and desync.text:
                # Decode HTML entities
                text = desync.text.replace('&#13;&#10;', '\n').replace('&#13;', '\n').replace('&#10;', '\n')
                lines = text.strip().split('\n')

                error = {
                    'module': '',
                    'error_type': '',
                    'message': '',
                    'traceback': []
                }

                for i, line in enumerate(lines):
                    if line.startswith('Failure:'):
                        error['module'] = line.replace('Failure:', '').strip()
                    elif '(' in line and 'Error' in line:
                        # Error line like: AttributeError: 'NoneType'...
                        error['message'] = line.strip()
                    elif 'Error:' in line or 'Exception:' in line:
                        error['message'] = line.strip()
                    elif line.strip().startswith('File '):
                        error['traceback'].append(line.strip())

                if error['module'] or error['message']:
                    errors.append(error)

    except Exception as e:
        errors.append({'module': 'parse_error', 'message': str(e), 'traceback': []})

    return errors


def show_exception_notification(filepath: Path) -> None:
    """Show a notification about the exception."""
    try:
        import services
        from ui.ui_dialog_notification import UiDialogNotification
        from sims4.localization import LocalizationHelperTuning

        client = services.client_manager().get_first_client()
        if client is None or client.active_sim_info is None:
            return

        errors = parse_exception_file(filepath)
        if not errors:
            return

        # Show first error
        err = errors[0]
        title = f"Exception: {err.get('module', 'Unknown')[:30]}"
        msg = err.get('message', 'No message')[:100]

        notification = UiDialogNotification.TunableFactory().default(
            client.active_sim_info,
            text=lambda *args: LocalizationHelperTuning.get_raw_text(msg),
            title=lambda *args: LocalizationHelperTuning.get_raw_text(title)
        )
        notification.show_dialog()
    except Exception as e:
        pass


def check_for_exceptions(_alarm_handle) -> None:
    """Alarm callback - check for new exceptions."""
    global _last_seen

    latest = get_latest_exception()
    if latest is None:
        return

    latest_name = str(latest)
    if _last_seen is None:
        # First run - just record current state
        _last_seen = latest_name
        return

    if latest_name != _last_seen:
        # New exception file!
        _last_seen = latest_name
        show_exception_notification(latest)


def console_log(msg: str) -> None:
    """Log to game console."""
    try:
        import services
        import sims4.commands
        client = services.client_manager().get_first_client()
        if client:
            output = sims4.commands.CheatOutput(client.id)
            output(f"[exwatch] {msg}")
    except Exception:
        pass


def start_watching() -> None:
    """Start watching for exceptions."""
    global _alarm_handle, _last_seen

    if _alarm_handle is not None:
        return

    import alarms
    import clock
    import services

    # Record current state
    latest = get_latest_exception()
    if latest:
        _last_seen = str(latest)

    # Check every 2 sim seconds
    interval = clock.interval_in_sim_minutes(2)

    # Use current zone as alarm owner
    owner = services.current_zone()

    _alarm_handle = alarms.add_alarm(
        owner,
        interval,
        check_for_exceptions,
        repeating=True,
        cross_zone=True
    )

    console_log("started - watching for exceptions")


def stop_watching() -> None:
    """Stop watching for exceptions."""
    global _alarm_handle

    if _alarm_handle is not None:
        import alarms
        alarms.cancel_alarm(_alarm_handle)
        _alarm_handle = None
