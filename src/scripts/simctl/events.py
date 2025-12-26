"""
Event capture and broadcasting for simctl.

Hooks into EA's event system and pushes events to watching clients.
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List, Optional, Set

def console_log(msg: str) -> None:
    """Log to simctl log file."""
    from simctl import simctl_server
    if hasattr(simctl_server, 'log'):
        simctl_server.log(msg)
    elif hasattr(simctl_server, 'console_log'):
        simctl_server.console_log(msg)

# Watching client sockets - stored in simctl_server to survive reloads
def _get_watchers() -> Set:
    from simctl import simctl_server
    if not hasattr(simctl_server, '_event_watchers'):
        simctl_server._event_watchers = set()
    return simctl_server._event_watchers

# Callback registry - also stored in simctl_server
def _get_callbacks() -> List[Dict]:
    from simctl import simctl_server
    if not hasattr(simctl_server, '_event_callbacks'):
        simctl_server._event_callbacks = []
    return simctl_server._event_callbacks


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
    callbacks = _get_callbacks()
    cb_id = len(callbacks)
    callbacks.append({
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
    callbacks = _get_callbacks()
    for i, cb in enumerate(callbacks):
        if cb['id'] == cb_id:
            callbacks.pop(i)
            return True
    return False


def clear_callbacks() -> None:
    """Clear all callbacks."""
    _get_callbacks().clear()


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


def _broadcast_callback_result(action: Dict, success: bool, result: Dict) -> None:
    """Broadcast callback result to all watchers."""
    status = {
        'type': 'callback_result',
        'action': action,
        'success': success,
        'result': result,
        'time': time.time()
    }
    msg = json.dumps(status).encode() + b'\n'

    watchers = _get_watchers()
    dead = []
    for sock in watchers:
        try:
            sock.sendall(msg)
        except Exception:
            dead.append(sock)

    for sock in dead:
        remove_watcher(sock)


def _execute_callback_action(action: Dict[str, Any], socket: Any = None) -> bool:
    """Execute a callback action. Returns True on success."""
    try:
        action_type = action.get('type')

        if action_type == 'push':
            from simctl.handlers import handle_push_interaction, console_log
            console_log(f"callback executing push: {action.get('interaction_name')} target={action.get('target_id')}")
            result = handle_push_interaction({
                'interaction_id': action.get('interaction_id'),
                'interaction_name': action.get('interaction_name'),
                'target_id': action.get('target_id')
            })
            success = result.get('success', False)
            console_log(f"callback result: success={success} error={result.get('error', 'none')}")

            # Broadcast to all watchers
            _broadcast_callback_result(action, success, result)

            return success

        elif action_type == 'push_all':
            # Push multiple interactions at once (for chaining mixers)
            from simctl.handlers import handle_push_interaction
            interactions = action.get('interactions', [])
            target_id = action.get('target_id')
            all_success = True

            for item in interactions:
                result = handle_push_interaction({
                    'interaction_id': item.get('id'),
                    'target_id': target_id
                })
                success = result.get('success', False)
                if not success:
                    all_success = False

                # Broadcast each result to all watchers
                _broadcast_callback_result(
                    {'type': 'push', 'interaction': item.get('name')},
                    success,
                    result
                )

            return all_success

        return False
    except Exception:
        return False


def process_callbacks(event_type: str, event_data: Dict[str, Any]) -> None:
    """Check and execute matching callbacks."""
    callbacks = _get_callbacks()
    fired = []

    for cb in callbacks:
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
        callbacks.remove(cb)


def add_watcher(sock) -> None:
    """Add a socket to the watch list."""
    _get_watchers().add(sock)


def remove_watcher(sock) -> None:
    """Remove a socket from the watch list."""
    _get_watchers().discard(sock)


def get_watchers() -> Set:
    """Get all watching sockets."""
    return _get_watchers()


def _get_game_time() -> Optional[str]:
    """Get current game time as HH:MM string."""
    try:
        import services
        time_service = services.time_service()
        if time_service:
            now = time_service.sim_now
            return f"{now.hour():02d}:{now.minute():02d}"
    except Exception as e:
        console_log(f"_get_game_time error: {e}")
    return None


def broadcast_event(event_type: str, data: Dict[str, Any]) -> None:
    """Push an event to all watching clients and process callbacks."""
    event = {
        'type': event_type,
        'time': time.time(),
        'game_time': _get_game_time(),
        'data': data
    }
    msg = json.dumps(event).encode() + b'\n'

    watchers = _get_watchers()
    dead = []
    for sock in watchers:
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
                    interaction_name = interaction.__class__.__name__
                    # Skip noisy UI/picker interactions
                    if interaction_name in ('SocialPickerSI', 'PickerSuperInteraction'):
                        return
                    data['interaction'] = interaction_name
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

                # Relationship events
                if 'Relationship' in event_name:
                    # Try to get the target sim and relationship track
                    if hasattr(resolver, 'get_resolved_arg'):
                        target_sim = resolver.get_resolved_arg('target_sim_info')
                        if target_sim:
                            data['target'] = f'{target_sim.first_name} {target_sim.last_name}'
                        # Try to get relationship track info
                        track = resolver.get_resolved_arg('relationship_track')
                        if track:
                            data['track'] = track.__name__ if hasattr(track, '__name__') else str(track)
                    # Also try event_kwargs
                    if hasattr(resolver, '_event_kwargs'):
                        kwargs = resolver._event_kwargs
                        if 'target_sim_info' in kwargs and 'target' not in data:
                            target = kwargs['target_sim_info']
                            if target:
                                data['target'] = f'{target.first_name} {target.last_name}'
                        if 'relationship_track' in kwargs:
                            data['track'] = str(kwargs['relationship_track'])

                # Whim events - try multiple ways to get whim data
                if 'Whim' in event_name:
                    whim = None
                    # Try get_resolved_arg first
                    if hasattr(resolver, 'get_resolved_arg'):
                        whim = resolver.get_resolved_arg('whim_completed')
                    # Try accessing event_kwargs directly
                    if whim is None and hasattr(resolver, '_event_kwargs'):
                        whim = resolver._event_kwargs.get('whim_completed')
                    if whim:
                        data['whim'] = whim.__class__.__name__
                        # Try to get display name from goal
                        if hasattr(whim, 'goal') and whim.goal:
                            try:
                                goal_name = whim.goal.__name__
                                data['goal'] = goal_name
                            except Exception:
                                pass
                        if hasattr(whim, 'fluff_description') and whim.fluff_description:
                            try:
                                data['whim_fluff'] = str(whim.fluff_description())
                            except Exception:
                                pass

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

        # Event types we care about
        event_types = [
            TestEvent.SkillLevelChange,
            TestEvent.InteractionComplete,
            TestEvent.InteractionStart,
            TestEvent.InteractionExitedPipeline,  # Failed/cancelled interactions
            TestEvent.MoodChange,
            TestEvent.BuffBeganEvent,
            TestEvent.RelationshipChanged,
            TestEvent.WhimCompleted,
        ]

        # Unregister old handler first (prevents duplicates on reload)
        if store._event_handler is not None:
            try:
                old_handler = store._event_handler
                console_log(f"events: unregistering old handler {id(old_handler)}")
                em.unregister(old_handler, event_types)
                console_log("events: unregistered old event handler")
            except Exception as e:
                console_log(f"events: failed to unregister old handler: {e}")

        store._event_handler = SimctlEventHandler()
        console_log(f"events: created new event handler {id(store._event_handler)}")

        # Check if handler is valid
        has_handle_event = hasattr(store._event_handler, 'handle_event')
        console_log(f"events: handler has handle_event: {has_handle_event}")

        # Check if event manager is enabled
        em_enabled = getattr(em, '_enabled', 'unknown')
        console_log(f"events: event manager enabled: {em_enabled}")

        # Register for interesting events
        try:
            em.register(store._event_handler, event_types)
            console_log("events: registered handler with event manager")
        except Exception as e:
            console_log(f"events: register failed: {e}")
            return False

        # Verify registration
        key = (event_types[0], None)
        if hasattr(em, '_test_event_callback_map'):
            registered = store._event_handler in em._test_event_callback_map.get(key, set())
            console_log(f"events: verified registration: {registered}")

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
        from event_testing.test_events import TestEvent

        event_types = [
            TestEvent.SkillLevelChange,
            TestEvent.InteractionComplete,
            TestEvent.InteractionStart,
            TestEvent.MoodChange,
            TestEvent.BuffBeganEvent,
            TestEvent.RelationshipChanged,
            TestEvent.WhimCompleted,
        ]

        em = services.get_event_manager()
        if em:
            em.unregister(store._event_handler, event_types)
    except Exception:
        pass

    store._event_handler = None
    _get_watchers().clear()
