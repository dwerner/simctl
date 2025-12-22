"""
Event capture and broadcasting for simctl.

Hooks into EA's event system and pushes events to watching clients.
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List, Optional, Set

# Watching client sockets
_watchers: Set = set()

# Callback registry: callbacks that execute when events fire
# Each callback: {event_type, action, remaining, filter, socket}
_callbacks: List[Dict] = []


def register_callback(
    event_type: str,
    action: Dict[str, Any],
    filter_data: Optional[Dict[str, Any]] = None,
    socket: Any = None
) -> int:
    """
    Register a callback to execute when an event fires.

    Args:
        event_type: Event type to match (e.g. 'InteractionComplete')
        action: Action to execute {'type': 'push', 'interaction': 'joke', 'target_id': 123}
        filter_data: Optional filter for event data (e.g. {'interaction': 'mixer_*'})
        socket: Optional socket to send status updates to

    Returns:
        Callback ID for tracking
    """
    cb_id = len(_callbacks)
    _callbacks.append({
        'id': cb_id,
        'event_type': event_type,
        'action': action,
        'filter': filter_data,
        'socket': socket,
        'fired': False
    })
    return cb_id


def remove_callback(cb_id: int) -> bool:
    """Remove a callback by ID."""
    for i, cb in enumerate(_callbacks):
        if cb['id'] == cb_id:
            _callbacks.pop(i)
            return True
    return False


def clear_callbacks() -> None:
    """Clear all callbacks."""
    _callbacks.clear()


def _match_filter(filter_data: Optional[Dict], event_data: Dict) -> bool:
    """Check if event data matches filter criteria."""
    if not filter_data:
        return True

    for key, pattern in filter_data.items():
        value = str(event_data.get(key, ''))
        if isinstance(pattern, str):
            # Wildcard matching: *foo*, foo*, *foo
            if pattern.startswith('*') and pattern.endswith('*'):
                # Contains match
                if pattern[1:-1].lower() not in value.lower():
                    return False
            elif pattern.endswith('*'):
                # Prefix match
                if not value.lower().startswith(pattern[:-1].lower()):
                    return False
            elif pattern.startswith('*'):
                # Suffix match
                if not value.lower().endswith(pattern[1:].lower()):
                    return False
            elif pattern.lower() != value.lower():
                # Exact match (case insensitive)
                return False
        elif value != str(pattern):
            return False
    return True


def _execute_callback_action(action: Dict[str, Any], socket: Any = None) -> bool:
    """Execute a callback action. Returns True on success."""
    try:
        action_type = action.get('type')

        if action_type == 'push':
            from simctl.handlers import handle_push_interaction
            result = handle_push_interaction({
                'interaction_id': action.get('interaction_id'),
                'interaction_name': action.get('interaction_name'),
                'target_id': action.get('target_id')
            })
            success = result.get('success', False)

            # Send status to socket if provided
            if socket:
                status = {
                    'type': 'callback_result',
                    'action': action,
                    'success': success,
                    'result': result
                }
                try:
                    socket.sendall(json.dumps(status).encode() + b'\n')
                except Exception:
                    pass

            return success

        return False
    except Exception:
        return False


def process_callbacks(event_type: str, event_data: Dict[str, Any]) -> None:
    """Check and execute matching callbacks."""
    fired = []

    for cb in _callbacks:
        if cb['fired']:
            continue
        if cb['event_type'] != event_type:
            continue
        if not _match_filter(cb.get('filter'), event_data):
            continue

        # Execute the action
        cb['fired'] = True
        fired.append(cb)
        _execute_callback_action(cb['action'], cb.get('socket'))

    # Remove fired callbacks
    for cb in fired:
        _callbacks.remove(cb)


def add_watcher(sock) -> None:
    """Add a socket to the watch list."""
    _watchers.add(sock)


def remove_watcher(sock) -> None:
    """Remove a socket from the watch list."""
    _watchers.discard(sock)


def get_watchers() -> Set:
    """Get all watching sockets."""
    return _watchers


def broadcast_event(event_type: str, data: Dict[str, Any]) -> None:
    """Push an event to all watching clients and process callbacks."""
    event = {
        'type': event_type,
        'time': time.time(),
        'data': data
    }
    msg = json.dumps(event).encode() + b'\n'

    dead = []
    for sock in _watchers:
        try:
            sock.sendall(msg)
        except Exception:
            dead.append(sock)

    for sock in dead:
        remove_watcher(sock)

    # Process registered callbacks
    process_callbacks(event_type, data)


class SimctlEventHandler:
    """Handler for EA's EventManagerService events."""

    def handle_event(self, sim_info, event_type, resolver):
        """Called by EA's event system when registered events fire."""
        # Only broadcast events for selectable (household) sims
        if sim_info and not sim_info.is_selectable:
            return

        data = {}

        # Extract sim name if available
        if sim_info:
            data['sim'] = f'{sim_info.first_name} {sim_info.last_name}'

        # Try to extract more data based on event type
        event_name = event_type.name if hasattr(event_type, 'name') else str(event_type)

        if resolver:
            try:
                # Skill events
                if hasattr(resolver, 'get_resolved_arg'):
                    skill = resolver.get_resolved_arg('skill')
                    if skill:
                        data['skill'] = skill.__class__.__name__
                        data['level'] = skill.get_user_value() if hasattr(skill, 'get_user_value') else None

                # Interaction events
                interaction = getattr(resolver, 'interaction', None)
                if interaction:
                    data['interaction'] = interaction.__class__.__name__
                    # Get target if any
                    if hasattr(interaction, 'target') and interaction.target:
                        target = interaction.target
                        if hasattr(target, 'first_name'):
                            data['target'] = f'{target.first_name} {target.last_name}'
                        elif hasattr(target, '__class__'):
                            data['target'] = target.__class__.__name__

                # Mood events
                if 'Mood' in event_name:
                    mood = sim_info.get_mood() if sim_info else None
                    if mood:
                        data['mood'] = mood.__name__

                # Buff events
                if 'Buff' in event_name:
                    buff = resolver.get_resolved_arg('buff') if hasattr(resolver, 'get_resolved_arg') else None
                    if buff:
                        data['buff'] = buff.__class__.__name__

            except Exception:
                pass

        broadcast_event(event_name, data)


# Global handler instance - stored in server module to survive reloads
def _get_handler_store():
    """Get handler storage from server module (survives event module reloads)."""
    from simctl import simctl_server
    if not hasattr(simctl_server, '_event_handler'):
        simctl_server._event_handler = None
    return simctl_server

def init_event_hooks() -> bool:
    """
    Register for game events. Call this when server starts.
    Returns True on success.
    """
    try:
        import services
        from event_testing.test_events import TestEvent

        em = services.get_event_manager()
        if em is None:
            return False

        store = _get_handler_store()

        # Unregister old handler first (prevents duplicates on reload)
        if store._event_handler is not None:
            try:
                em.unregister(store._event_handler)
            except Exception:
                pass

        store._event_handler = SimctlEventHandler()

        # Register for interesting events
        em.register(store._event_handler, [
            TestEvent.SkillLevelChange,
            TestEvent.InteractionComplete,
            TestEvent.InteractionStart,
            TestEvent.MoodChange,
            TestEvent.BuffBeganEvent,
            TestEvent.RelationshipChanged,
        ])

        return True
    except Exception:
        return False


def cleanup_event_hooks() -> None:
    """Unregister event hooks. Call when server stops."""
    store = _get_handler_store()

    if store._event_handler is None:
        return

    try:
        import services

        em = services.get_event_manager()
        if em:
            em.unregister(store._event_handler)
    except Exception:
        pass

    store._event_handler = None
    _watchers.clear()
