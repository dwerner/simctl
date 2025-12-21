"""
Request handlers for sim control.

Each handler takes a request dict and returns a response dict.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def console_log(msg: str) -> None:
    """Log a message to the game console."""
    try:
        import services
        import sims4.commands
        client = services.client_manager().get_first_client()
        if client:
            output = sims4.commands.CheatOutput(client.id)
            output(f"[simctl] {msg}")
    except Exception:
        pass


def handle_ping(request: Dict[str, Any]) -> Dict[str, Any]:
    """Simple ping/pong for connection testing."""
    console_log("ping")
    return {'pong': True}


def handle_get_sims(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get all sims in the current world."""
    import services
    console_log("get_sims")

    sim_info_manager = services.sim_info_manager()
    if sim_info_manager is None:
        return {'error': 'No sim info manager available'}

    sims = []
    for sim_info in sim_info_manager.get_all():
        sim_data = {
            'id': sim_info.sim_id,
            'first_name': sim_info.first_name,
            'last_name': sim_info.last_name,
            'age': str(sim_info.age),
            'is_instanced': sim_info.is_instanced(),
        }

        # Add household info if available
        if sim_info.household:
            sim_data['household'] = sim_info.household.name
            sim_data['household_id'] = sim_info.household.id

        # Add mood if sim is instanced
        if sim_info.is_instanced():
            sim = sim_info.get_sim_instance()
            if sim:
                mood = sim_info.get_mood()
                if mood:
                    sim_data['mood'] = mood.__name__

        sims.append(sim_data)

    return {'sims': sims, 'count': len(sims)}


def handle_get_active_sim(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get the currently active (selected) sim."""
    import services
    console_log("get_active_sim")

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    sim_info = client.active_sim_info
    if sim_info is None:
        return {'error': 'No active sim'}

    result = {
        'id': sim_info.sim_id,
        'first_name': sim_info.first_name,
        'last_name': sim_info.last_name,
        'age': str(sim_info.age),
    }

    # Add position if instanced
    if sim_info.is_instanced():
        sim = sim_info.get_sim_instance()
        if sim:
            pos = sim.position
            result['position'] = {'x': pos.x, 'y': pos.y, 'z': pos.z}

            # Get current interaction
            if sim.queue and sim.queue.running:
                interaction = sim.queue.running
                result['current_action'] = interaction.__class__.__name__

    if sim_info.household:
        result['household'] = sim_info.household.name
        result['funds'] = sim_info.household.funds.money

    return result


def handle_get_lot_objects(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get objects on the current lot."""
    import services

    object_manager = services.object_manager()
    if object_manager is None:
        return {'error': 'No object manager available'}

    # Limit to prevent huge responses
    limit = request.get('limit', 100)
    object_type = request.get('type')  # Optional filter

    objects = []
    for obj in object_manager.get_all():
        if len(objects) >= limit:
            break

        obj_data = {
            'id': obj.id,
            'definition_id': obj.definition.id if obj.definition else None,
            'name': obj.__class__.__name__,
        }

        # Position
        if hasattr(obj, 'position'):
            pos = obj.position
            obj_data['position'] = {'x': pos.x, 'y': pos.y, 'z': pos.z}

        objects.append(obj_data)

    return {'objects': objects, 'count': len(objects)}


def handle_get_needs(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get needs/motives for a sim."""
    import services

    sim_id = request.get('sim_id')

    if sim_id:
        sim_info_manager = services.sim_info_manager()
        sim_info = sim_info_manager.get(sim_id)
    else:
        # Default to active sim
        client = services.client_manager().get_first_client()
        if client is None:
            return {'error': 'No client found'}
        sim_info = client.active_sim_info

    if sim_info is None:
        return {'error': 'Sim not found'}

    # Get commodity tracker (needs)
    tracker = sim_info.commodity_tracker
    if tracker is None:
        return {'error': 'No commodity tracker'}

    needs = {}
    for commodity in tracker:
        # Filter to just motives (needs)
        name = commodity.__class__.__name__
        if 'Motive' in name or 'Commodity_Motive' in name:
            needs[name] = {
                'value': commodity.get_value(),
                'min': commodity.min_value,
                'max': commodity.max_value,
            }

    return {
        'sim_id': sim_info.sim_id,
        'sim_name': f'{sim_info.first_name} {sim_info.last_name}',
        'needs': needs
    }


def handle_push_interaction(request: Dict[str, Any]) -> Dict[str, Any]:
    """Push an interaction to a sim's queue."""
    import services
    import sims4.resources
    from interactions.context import InteractionContext
    from interactions.priority import Priority

    sim_id = request.get('sim_id')
    interaction_id = request.get('interaction_id')
    target_id = request.get('target_id')

    if not interaction_id:
        return {'error': 'Missing interaction_id'}

    # Get client
    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    # Get sim
    if sim_id:
        sim_info_manager = services.sim_info_manager()
        sim_info = sim_info_manager.get(sim_id)
    else:
        sim_info = client.active_sim_info

    if sim_info is None or not sim_info.is_instanced():
        return {'error': 'Sim not instanced'}

    sim = sim_info.get_sim_instance()

    # Check queue capacity
    if not sim.queue.can_queue_visible_interaction():
        return {'error': 'Interaction queue is full'}

    # Get target object if specified
    target = None
    if target_id:
        object_manager = services.object_manager()
        target = object_manager.get(target_id)
        if target is None:
            return {'error': f'Target object {target_id} not found'}

    # Get interaction affordance
    affordance_manager = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    affordance = affordance_manager.get(interaction_id)

    if affordance is None:
        return {'error': f'Interaction {interaction_id} not found'}

    # Push the interaction
    context = InteractionContext(
        sim,
        InteractionContext.SOURCE_SCRIPT_WITH_USER_INTENT,
        Priority.High,
        client=client,
        pick=None
    )

    result = sim.push_super_affordance(affordance, target, context)

    # Always log the full result for debugging
    console_log(f"push result: {result}")

    if result:
        console_log(f"push: {affordance.__name__} -> {sim_info.first_name}")
        # Include full result details even on success
        return {
            'success': True,
            'sim_id': sim_info.sim_id,
            'interaction': affordance.__name__,
            'result': str(result),
        }
    else:
        console_log(f"push FAILED: {affordance.__name__} - {result}")
        # Extract details from EnqueueResult
        details = str(result)
        test_result = str(result.test_result) if hasattr(result, 'test_result') else None
        exec_result = str(result.execute_result) if hasattr(result, 'execute_result') else None
        return {
            'success': False,
            'error': details,
            'interaction': affordance.__name__,
            'test_result': test_result,
            'execute_result': exec_result,
        }


def handle_say(request: Dict[str, Any]) -> Dict[str, Any]:
    """Make a sim say something via notification."""
    import services
    from ui.ui_dialog_notification import UiDialogNotification
    from sims4.localization import LocalizationHelperTuning

    message = request.get('message', 'Hello!')
    console_log(f"say: {message[:50]}")
    title = request.get('title')

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    sim_info = client.active_sim_info
    if sim_info is None:
        return {'error': 'No active sim'}

    # Build notification
    if title is None:
        title = f'{sim_info.first_name} says:'

    notification = UiDialogNotification.TunableFactory().default(
        sim_info,
        text=lambda *args: LocalizationHelperTuning.get_raw_text(message),
        title=lambda *args: LocalizationHelperTuning.get_raw_text(title)
    )
    notification.show_dialog()

    return {'success': True, 'message': message}


def handle_set_active_sim(request: Dict[str, Any]) -> Dict[str, Any]:
    """Switch to a different sim."""
    import services
    console_log(f"set_active_sim: {request.get('sim_id')}")

    sim_id = request.get('sim_id')
    if not sim_id:
        return {'error': 'Missing sim_id'}

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    sim_info_manager = services.sim_info_manager()
    sim_info = sim_info_manager.get(sim_id)

    if sim_info is None:
        return {'error': f'Sim {sim_id} not found'}

    if not sim_info.is_selectable:
        return {'error': 'Sim is not selectable'}

    client.set_active_sim(sim_info)

    return {
        'success': True,
        'active_sim': f'{sim_info.first_name} {sim_info.last_name}'
    }


def handle_get_interactions(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get available interactions for the active sim on a target."""
    import services

    target_id = request.get('target_id')

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    sim_info = client.active_sim_info
    if sim_info is None or not sim_info.is_instanced():
        return {'error': 'No active sim'}

    sim = sim_info.get_sim_instance()

    # Get target
    if target_id:
        object_manager = services.object_manager()
        target = object_manager.get(target_id)
        if target is None:
            return {'error': f'Target {target_id} not found'}
    else:
        target = sim  # Self interactions

    # Get available interactions (this is simplified - real implementation is complex)
    interactions = []
    try:
        for affordance in target.potential_interactions():
            interactions.append({
                'id': affordance.guid64 if hasattr(affordance, 'guid64') else None,
                'name': affordance.__name__,
            })
    except Exception:
        pass

    return {'interactions': interactions[:50]}  # Limit response size


def handle_search_interactions(request: Dict[str, Any]) -> Dict[str, Any]:
    """Search for interactions by name."""
    import services
    import sims4.resources

    query = request.get('query', '').lower()
    limit = request.get('limit', 20)

    if not query:
        return {'error': 'Missing query'}

    console_log(f"search_interactions: {query}")

    affordance_manager = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    if affordance_manager is None:
        return {'error': 'No affordance manager'}

    results = []
    for affordance in affordance_manager.types.values():
        name = affordance.__name__
        if query in name.lower():
            results.append({
                'id': affordance.guid64 if hasattr(affordance, 'guid64') else None,
                'name': name,
            })
            if len(results) >= limit:
                break

    return {'interactions': results, 'count': len(results)}


def handle_get_queue(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get the sim's current interaction queue."""
    import services

    sim_id = request.get('sim_id')

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    if sim_id:
        sim_info_manager = services.sim_info_manager()
        sim_info = sim_info_manager.get(sim_id)
    else:
        sim_info = client.active_sim_info

    if sim_info is None or not sim_info.is_instanced():
        return {'error': 'Sim not instanced'}

    sim = sim_info.get_sim_instance()

    queue_items = []

    # Current running interaction
    if sim.queue.running:
        queue_items.append({
            'status': 'running',
            'name': sim.queue.running.__class__.__name__,
        })

    # Queued interactions
    for interaction in sim.queue:
        queue_items.append({
            'status': 'queued',
            'name': interaction.__class__.__name__,
        })

    return {
        'sim': f'{sim_info.first_name} {sim_info.last_name}',
        'queue': queue_items,
        'count': len(queue_items)
    }


def handle_cancel_interactions(request: Dict[str, Any]) -> Dict[str, Any]:
    """Cancel all queued interactions for a sim."""
    import services

    sim_id = request.get('sim_id')

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    if sim_id:
        sim_info_manager = services.sim_info_manager()
        sim_info = sim_info_manager.get(sim_id)
    else:
        sim_info = client.active_sim_info

    if sim_info is None or not sim_info.is_instanced():
        return {'error': 'Sim not instanced'}

    sim = sim_info.get_sim_instance()
    sim.queue.cancel_all()

    console_log(f"cancel_all: {sim_info.first_name}")
    return {'success': True, 'sim': f'{sim_info.first_name} {sim_info.last_name}'}


# Handler registry
HANDLERS = {
    'ping': handle_ping,
    'get_sims': handle_get_sims,
    'get_active_sim': handle_get_active_sim,
    'get_lot_objects': handle_get_lot_objects,
    'get_needs': handle_get_needs,
    'get_interactions': handle_get_interactions,
    'push_interaction': handle_push_interaction,
    'search_interactions': handle_search_interactions,
    'get_queue': handle_get_queue,
    'cancel_interactions': handle_cancel_interactions,
    'say': handle_say,
    'set_active_sim': handle_set_active_sim,
}
