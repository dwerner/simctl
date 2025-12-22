"""
Event capture and broadcasting for simctl.

Hooks into EA's event system and pushes events to watching clients.
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Set

# Watching client sockets
_watchers: Set = set()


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
    """Push an event to all watching clients."""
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


# Global handler instance
_handler = None


def init_event_hooks() -> bool:
    """
    Register for game events. Call this when server starts.
    Returns True on success.
    """
    global _handler

    try:
        import services
        from event_testing.test_events import TestEvent

        em = services.get_event_manager()
        if em is None:
            return False

        # Unregister old handler first (prevents duplicates on zone change)
        if _handler is not None:
            try:
                em.unregister(_handler)
            except Exception:
                pass

        _handler = SimctlEventHandler()

        # Register for interesting events
        em.register(_handler, [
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
    global _handler

    if _handler is None:
        return

    try:
        import services
        from event_testing.test_events import TestEvent

        em = services.get_event_manager()
        if em:
            em.unregister(_handler)
    except Exception:
        pass

    _handler = None
    _watchers.clear()
