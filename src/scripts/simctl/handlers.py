"""
Request handlers for sim control.

Each handler takes a request dict and returns a response dict.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def console_log(msg: str) -> None:
    """Log a message to the game console and simctl log."""
    # Also log to simctl log file
    from simctl import simctl_server
    if hasattr(simctl_server, 'log'):
        simctl_server.log(msg)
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

        # Add mood and position if sim is instanced
        if sim_info.is_instanced():
            sim = sim_info.get_sim_instance()
            if sim:
                mood = sim_info.get_mood()
                if mood:
                    sim_data['mood'] = mood.__name__
                # Add position
                if hasattr(sim, 'position'):
                    pos = sim.position
                    sim_data['position'] = {
                        'x': pos.x,
                        'y': pos.y,
                        'z': pos.z,
                    }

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
    # Get all commodities and filter by visible flag (indicates UI-shown motives)
    all_commodities = tracker.get_all_commodities() if hasattr(tracker, 'get_all_commodities') else tracker
    for commodity in all_commodities:
        # visible property indicates this is a motive shown in the UI
        if hasattr(commodity, 'visible') and commodity.visible:
            # Use stat_type name for cleaner display
            if hasattr(commodity, 'stat_type') and commodity.stat_type:
                name = commodity.stat_type.__name__
            else:
                name = commodity.__class__.__name__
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

    # Get target object or sim if specified
    target = None
    if target_id:
        # Try object manager first
        object_manager = services.object_manager()
        target = object_manager.get(target_id)
        # If not found, try sim info manager (for sim targets)
        if target is None:
            sim_info_manager = services.sim_info_manager()
            target_sim_info = sim_info_manager.get(target_id)
            if target_sim_info and target_sim_info.is_instanced():
                target = target_sim_info.get_sim_instance()
        if target is None:
            return {'error': f'Target {target_id} not found'}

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

    # Create interaction context (like the pie menu does)
    context = client.create_interaction_context(sim)

    # Get available interactions
    interactions = []
    try:
        for aop in target.potential_interactions(context):
            affordance = aop.affordance
            interactions.append({
                'id': affordance.guid64 if hasattr(affordance, 'guid64') else None,
                'name': affordance.__name__,
            })
    except Exception as e:
        return {'error': str(e), 'interactions': []}

    return {'interactions': interactions[:50]}  # Limit response size


def handle_search_interactions(request: Dict[str, Any]) -> Dict[str, Any]:
    """Search for interactions by name."""
    import services
    import sims4.resources

    query = request.get('query', '').lower()
    limit = request.get('limit', 20)
    exact_only = request.get('exact', False)

    if not query:
        return {'error': 'Missing query'}

    console_log(f"search_interactions: {query} (exact={exact_only})")

    affordance_manager = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    if affordance_manager is None:
        return {'error': 'No affordance manager'}

    exact_matches = []
    partial_matches = []
    for affordance in affordance_manager.types.values():
        name = affordance.__name__
        name_lower = name.lower()
        if name_lower == query:
            exact_matches.append({
                'id': affordance.guid64 if hasattr(affordance, 'guid64') else None,
                'name': name,
            })
        elif not exact_only and query in name_lower:
            partial_matches.append({
                'id': affordance.guid64 if hasattr(affordance, 'guid64') else None,
                'name': name,
            })

    # Return exact matches first, then partial matches (if not exact_only)
    results = exact_matches + partial_matches
    results = results[:limit]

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


def handle_get_time(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get current game time."""
    import services

    time_service = services.time_service()
    if time_service is None:
        return {'error': 'No time service'}

    now = time_service.sim_now

    days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

    return {
        'hour': now.hour(),
        'minute': now.minute(),
        'day': now.day(),
        'day_name': days[now.day() % 7],
        'week': now.week(),
        'is_day': time_service.is_day_time(),
    }


def handle_get_mood(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get current mood for a sim."""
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

    if sim_info is None:
        return {'error': 'Sim not found'}

    mood = sim_info.get_mood()
    mood_intensity = sim_info.get_mood_intensity()

    return {
        'sim_id': sim_info.sim_id,
        'sim_name': f'{sim_info.first_name} {sim_info.last_name}',
        'mood': mood.__name__ if mood else 'Unknown',
        'intensity': mood_intensity,
    }


def handle_get_relationships(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get relationships for a sim."""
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

    if sim_info is None:
        return {'error': 'Sim not found'}

    rel_tracker = sim_info.relationship_tracker
    if rel_tracker is None:
        return {'error': 'No relationship tracker'}

    relationships = []
    sim_info_manager = services.sim_info_manager()

    # Try to get has_met relationship bit for checking
    has_met_bit = None
    try:
        import sims4.resources
        bit_manager = services.get_instance_manager(sims4.resources.Types.RELATIONSHIP_BIT)
        # Search for has_met bit - try multiple patterns
        for bit in bit_manager.types.values():
            name = getattr(bit, '__name__', '') or ''
            # Check for various has_met patterns
            if 'has_met' in name.lower() or 'hasmet' in name.lower() or name == 'has_met':
                has_met_bit = bit
                break
        # If not found by name, try getting by common tuning ID (16650 is typical)
        if has_met_bit is None:
            has_met_bit = bit_manager.get(16650)
    except Exception:
        pass

    for rel in rel_tracker:
        target_sim_id = rel.get_other_sim_id(sim_info.sim_id) if hasattr(rel, 'get_other_sim_id') else None
        if target_sim_id:
            target_info = sim_info_manager.get(target_sim_id)
            if target_info:
                # Get relationship score
                rel_score = rel.get_relationship_score(sim_info.sim_id, target_sim_id) if hasattr(rel, 'get_relationship_score') else 0
                # Check has_met bit
                has_met = False
                if has_met_bit:
                    try:
                        has_met = rel_tracker.has_bit(target_sim_id, has_met_bit)
                    except Exception:
                        pass
                relationships.append({
                    'sim_id': target_sim_id,
                    'name': f'{target_info.first_name} {target_info.last_name}',
                    'score': rel_score,
                    'has_met': has_met,
                })

    return {
        'sim_id': sim_info.sim_id,
        'sim_name': f'{sim_info.first_name} {sim_info.last_name}',
        'relationships': relationships,
        'count': len(relationships),
    }


def handle_get_speed(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get current game speed and state."""
    import services
    from clock import ClockSpeedMode

    clock = services.game_clock_service()
    if clock is None:
        return {'error': 'No clock service'}

    zone = services.current_zone()

    speed = clock.clock_speed
    speed_names = {
        ClockSpeedMode.PAUSED: 'paused',
        ClockSpeedMode.NORMAL: 'normal',
        ClockSpeedMode.SPEED2: 'speed2',
        ClockSpeedMode.SPEED3: 'speed3',
        ClockSpeedMode.SUPER_SPEED3: 'super_speed3',
    }

    return {
        'speed': speed_names.get(speed, str(speed)),
        'speed_value': int(speed),
        'paused': speed == ClockSpeedMode.PAUSED,
        'build_mode': zone.is_in_build_buy if zone else False,
    }


def _extract_dialog_info(dialog_id, dialog) -> Dict[str, Any]:
    """Extract info from a dialog object."""
    dialog_info = {
        'id': dialog_id,
        'type': dialog.__class__.__name__,
    }

    # Try to get dialog title/text
    if hasattr(dialog, 'title') and dialog.title:
        try:
            dialog_info['title'] = str(dialog.title())
        except Exception:
            pass

    # Try to get picker rows/options
    options = []

    # Check for picker_rows (standard picker dialogs)
    rows = None
    if hasattr(dialog, 'picker_rows'):
        rows = dialog.picker_rows
    elif hasattr(dialog, '_picker_rows'):
        rows = dialog._picker_rows

    if rows:
        for idx, row in enumerate(rows):
            option = {'index': idx}
            if hasattr(row, 'name') and row.name:
                try:
                    option['name'] = str(row.name)
                except Exception:
                    option['name'] = repr(row.name)
            if hasattr(row, 'row_description') and row.row_description:
                try:
                    option['description'] = str(row.row_description)
                except Exception:
                    pass
            if hasattr(row, 'is_enable'):
                option['enabled'] = row.is_enable
            if hasattr(row, 'tag'):
                option['tag'] = str(row.tag) if row.tag else None
            if hasattr(row, 'option_id'):
                option['option_id'] = row.option_id
            # For sim pickers, get sim_id and look up name
            if hasattr(row, 'sim_id') and row.sim_id:
                option['sim_id'] = row.sim_id
                # Look up sim name from sim_id
                try:
                    import services
                    sim_info = services.sim_info_manager().get(row.sim_id)
                    if sim_info:
                        option['name'] = f"{sim_info.first_name} {sim_info.last_name}"
                except Exception:
                    pass
            if hasattr(row, 'sim_info') and row.sim_info:
                option['name'] = f"{row.sim_info.first_name} {row.sim_info.last_name}"
                option['sim_id'] = row.sim_info.sim_id
            # Check tag for sim info (common pattern)
            if hasattr(row, 'tag') and row.tag:
                if hasattr(row.tag, 'first_name'):
                    option['name'] = f"{row.tag.first_name} {row.tag.last_name}"
                    option['sim_id'] = row.tag.sim_id
            options.append(option)

    dialog_info['options'] = options
    dialog_info['option_count'] = len(options)
    return dialog_info


def handle_get_dialog(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get the currently open dialog and its options."""
    import services

    console_log("get_dialog")

    dialogs = []

    # Method 1: Check ui_dialog_service._active_dialogs (button dialogs)
    ui_dialog_service = services.ui_dialog_service()
    if ui_dialog_service:
        active_dialogs = getattr(ui_dialog_service, '_active_dialogs', {})
        for dialog_id, dialog in active_dialogs.items():
            dialogs.append(_extract_dialog_info(dialog_id, dialog))

    # Method 2: Check running interaction for picker dialog
    client = services.client_manager().get_first_client()
    if client and client.active_sim_info:
        sim_info = client.active_sim_info
        if sim_info.is_instanced():
            sim = sim_info.get_sim_instance()
            if sim and sim.queue and sim.queue.running:
                interaction = sim.queue.running
                console_log(f"Running interaction: {interaction.__class__.__name__}")
                # Check for picker dialog on interaction
                picker_dialog = getattr(interaction, '_dialog', None)
                console_log(f"_dialog: {picker_dialog}")
                if picker_dialog is None:
                    picker_dialog = getattr(interaction, '_picker_dialog', None)
                    console_log(f"_picker_dialog: {picker_dialog}")
                if picker_dialog:
                    console_log(f"Found picker on interaction: {type(picker_dialog)}")
                    dialogs.append(_extract_dialog_info(id(picker_dialog), picker_dialog))

    if not dialogs:
        return {'dialog': None, 'message': 'No active dialog'}

    return {
        'dialogs': dialogs,
        'count': len(dialogs),
    }


def handle_dialog_select(request: Dict[str, Any]) -> Dict[str, Any]:
    """Select an option from the current dialog."""
    import services

    option_index = request.get('index')
    dialog_id = request.get('dialog_id')

    console_log(f"dialog_select: index={option_index}, dialog_id={dialog_id}")

    ui_dialog_service = services.ui_dialog_service()
    if ui_dialog_service is None:
        return {'error': 'No UI dialog service'}

    active_dialogs = getattr(ui_dialog_service, '_active_dialogs', {})
    if not active_dialogs:
        return {'error': 'No active dialog'}

    # Find the dialog
    dialog = None
    if dialog_id:
        dialog = active_dialogs.get(dialog_id)
    else:
        # Use the most recent dialog
        if active_dialogs:
            dialog_id = max(active_dialogs.keys())
            dialog = active_dialogs[dialog_id]

    if dialog is None:
        return {'error': f'Dialog {dialog_id} not found'}

    # Get the picker rows
    picker_rows = None
    if hasattr(dialog, 'picker_rows'):
        picker_rows = dialog.picker_rows
    elif hasattr(dialog, '_picker_rows'):
        picker_rows = dialog._picker_rows

    if picker_rows is None or len(picker_rows) == 0:
        return {'error': 'Dialog has no picker rows'}

    if option_index is None:
        return {'error': 'Missing index parameter'}

    if option_index < 0 or option_index >= len(picker_rows):
        return {'error': f'Index {option_index} out of range (0-{len(picker_rows)-1})'}

    # Get the selected row
    selected_row = picker_rows[option_index]
    tag = getattr(selected_row, 'tag', None)

    # Try to simulate selection and close
    try:
        from ui.ui_dialog import ButtonType

        # For sim pickers: mark row selected
        if hasattr(selected_row, 'is_selected'):
            selected_row.is_selected = True
            console_log(f"Marked row {option_index} as selected")

        # Get the tag (usually sim_id or sim_info)
        tag = getattr(selected_row, 'tag', None)
        console_log(f"Row tag: {tag}")

        # For picker dialogs: set result, call respond, and distribute close
        if hasattr(dialog, 'respond') and hasattr(dialog, 'picked_results'):
            console_log(f"Setting picked_results and responding")
            dialog.picked_results = [selected_row]
            dialog.response = 0  # OK

            # Try to distribute a close message to UI
            try:
                from distributor.ops import GenericProtocolBufferOp
                from distributor.system import Distributor
                from protocolbuffers import Dialog_pb2
                from protocolbuffers.DistributorOps_pb2 import Operation

                distributor = Distributor.instance()
                if distributor:
                    msg = Dialog_pb2.UiDialogCloseRequest()
                    msg.dialog_id = dialog_id
                    op = GenericProtocolBufferOp(Operation.UI_DIALOG_CLOSE, msg)
                    distributor.add_op_with_no_owner(op)
                    console_log(f"Distributed close for dialog {dialog_id}")
            except Exception as e:
                console_log(f"Close distribute failed: {e}")

            # Call respond which triggers callback
            dialog.respond(0)

            # Remove from tracking
            if dialog_id in active_dialogs:
                del active_dialogs[dialog_id]

            return {
                'success': True,
                'method': 'respond_with_close',
                'dialog_id': dialog_id,
                'index': option_index,
            }

        # Try direct response with picked_results set
        if hasattr(dialog, 'picked_results'):
            dialog.picked_results = [selected_row]
            console_log(f"Set picked_results")

        # Try respond with ButtonType.DIALOG_RESPONSE_OK
        if hasattr(dialog, 'respond'):
            try:
                dialog.respond(ButtonType.DIALOG_RESPONSE_OK)
                console_log(f"dialog.respond(DIALOG_RESPONSE_OK)")
                return {
                    'success': True,
                    'method': 'respond_ok',
                    'dialog_id': dialog_id,
                    'index': option_index,
                }
            except Exception as e:
                console_log(f"respond failed: {e}")

        # Fallback: use dialog_respond service
        if hasattr(ui_dialog_service, 'dialog_respond'):
            option_id = getattr(selected_row, 'option_id', option_index)
            ui_dialog_service.dialog_respond(dialog_id, option_id)
            console_log(f"dialog_respond: {dialog_id}, {option_id}")
            return {
                'success': True,
                'method': 'dialog_respond',
                'dialog_id': dialog_id,
                'index': option_index,
                'option_id': option_id,
            }

        return {'error': 'No method available to respond to dialog'}

    except Exception as e:
        console_log(f"dialog_select error: {e}")
        return {'error': str(e)}


def handle_set_speed(request: Dict[str, Any]) -> Dict[str, Any]:
    """Set game speed. speed can be: 'pause', 'normal', 'speed2', 'speed3' or 0-3."""
    import services
    from clock import ClockSpeedMode

    speed_arg = request.get('speed')
    if speed_arg is None:
        return {'error': 'Missing speed parameter'}

    # Map string names to ClockSpeedMode
    speed_map = {
        'pause': ClockSpeedMode.PAUSED,
        'paused': ClockSpeedMode.PAUSED,
        'normal': ClockSpeedMode.NORMAL,
        'play': ClockSpeedMode.NORMAL,
        'speed2': ClockSpeedMode.SPEED2,
        'fast': ClockSpeedMode.SPEED2,
        'speed3': ClockSpeedMode.SPEED3,
        'fastest': ClockSpeedMode.SPEED3,
    }

    if isinstance(speed_arg, str):
        speed = speed_map.get(speed_arg.lower())
        if speed is None:
            return {'error': f'Unknown speed: {speed_arg}', 'valid': list(speed_map.keys())}
    elif isinstance(speed_arg, int):
        if speed_arg < 0 or speed_arg > 3:
            return {'error': f'Speed must be 0-3, got {speed_arg}'}
        speed = ClockSpeedMode(speed_arg)
    else:
        return {'error': 'speed must be string or int'}

    clock = services.game_clock_service()
    if clock is None:
        return {'error': 'No clock service'}

    success = clock.set_clock_speed(speed)
    console_log(f"set_speed: {speed.name} -> {'ok' if success else 'failed'}")

    return {
        'success': success,
        'speed': speed.name.lower(),
    }


def handle_list_careers(request: Dict[str, Any]) -> Dict[str, Any]:
    """List available careers."""
    import services
    import sims4.resources

    console_log("list_careers")

    career_manager = services.get_instance_manager(sims4.resources.Types.CAREER)
    if career_manager is None:
        return {'error': 'No career manager'}

    careers = []
    for career in career_manager.types.values():
        career_info = {
            'id': career.guid64 if hasattr(career, 'guid64') else None,
            'name': career.__name__,
        }
        # Get display name if available
        if hasattr(career, 'career_name') and career.career_name:
            try:
                career_info['display_name'] = str(career.career_name)
            except Exception:
                pass
        # Get starting track
        if hasattr(career, 'start_track') and career.start_track:
            career_info['start_track_id'] = career.start_track.guid64 if hasattr(career.start_track, 'guid64') else None
        careers.append(career_info)

    return {'careers': careers, 'count': len(careers)}


def handle_select_career(request: Dict[str, Any]) -> Dict[str, Any]:
    """Select a career for a sim (bypasses career picker UI)."""
    import services
    import sims4.resources
    import sims4.commands

    career_id = request.get('career_id')
    if career_id is None:
        return {'error': 'Missing career_id'}

    console_log(f"select_career: {career_id}")

    # Get active sim
    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}
    sim_info = client.active_sim_info
    if sim_info is None:
        return {'error': 'No active sim'}

    # Get the career
    career_manager = services.get_instance_manager(sims4.resources.Types.CAREER)
    career = career_manager.get(career_id)
    if career is None:
        return {'error': f'Career {career_id} not found'}

    # Get start track
    if not hasattr(career, 'start_track') or career.start_track is None:
        return {'error': f'Career {career.__name__} has no start track'}

    track_id = career.start_track.guid64

    # Execute the select_career command
    # careers.select_career sim_id career_id track_id level
    cmd = f"careers.select_career {sim_info.sim_id} {career_id} {track_id} 1"
    console_log(f"Executing: {cmd}")

    try:
        sims4.commands.execute(cmd, client.id)
        return {
            'success': True,
            'career': career.__name__,
            'sim': f'{sim_info.first_name} {sim_info.last_name}',
        }
    except Exception as e:
        return {'error': str(e)}


def handle_list_lots(request: Dict[str, Any]) -> Dict[str, Any]:
    """List all available lots/zones."""
    import services
    import build_buy
    import sims4.resources

    console_log("list_lots")

    persistence = services.get_persistence_service()
    if persistence is None:
        return {'error': 'No persistence service'}

    current_zone_id = services.current_zone_id()
    lots = []

    try:
        venue_manager = services.get_instance_manager(sims4.resources.Types.VENUE)

        for neighborhood in persistence.get_neighborhoods_proto_buf_gen():
            neighborhood_name = neighborhood.name or "Unknown"

            for lot in neighborhood.lots:
                zone_id = lot.zone_instance_id
                zone_proto = persistence.get_zone_proto_buff(zone_id)

                if zone_proto is None:
                    continue

                lot_info = {
                    'zone_id': zone_id,
                    'lot_id': zone_proto.lot_id if hasattr(zone_proto, 'lot_id') else zone_id,
                    'world_id': zone_proto.world_id if hasattr(zone_proto, 'world_id') else 0,
                    'name': zone_proto.name or f"Lot {zone_id}",
                    'neighborhood': neighborhood_name,
                    'is_current': zone_id == current_zone_id,
                }

                # Get venue type
                try:
                    venue_type = build_buy.get_current_venue(zone_id)
                    if venue_type and venue_manager:
                        venue_tuning = venue_manager.get(venue_type)
                        if venue_tuning:
                            lot_info['venue'] = venue_tuning.__name__
                except Exception:
                    pass

                # Check if residential (has household)
                household_id = persistence.get_household_id_from_zone_id(zone_id)
                lot_info['residential'] = household_id is not None and household_id != 0

                lots.append(lot_info)

    except Exception as e:
        return {'error': str(e)}

    return {'lots': lots, 'count': len(lots)}


def handle_travel(request: Dict[str, Any]) -> Dict[str, Any]:
    """Travel to a specific lot/zone."""
    import services
    from world.travel_service import travel_sims_to_zone

    zone_id = request.get('zone_id')
    if not zone_id:
        return {'error': 'Missing zone_id'}

    console_log(f"travel to zone {zone_id}")

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    sim_info = client.active_sim_info
    if sim_info is None:
        return {'error': 'No active sim'}

    # Get zone info for lot name
    persistence = services.get_persistence_service()
    zone_proto = persistence.get_zone_proto_buff(zone_id)
    if zone_proto is None:
        return {'error': f'Zone {zone_id} not found'}

    lot_name = zone_proto.name or f"Lot {zone_id}"

    # Use travel_service to trigger zone travel
    try:
        travel_sims_to_zone((sim_info.sim_id,), zone_id)
        return {
            'success': True,
            'zone_id': zone_id,
            'lot_name': lot_name,
        }
    except Exception as e:
        return {'error': str(e)}


def handle_phone_call(request: Dict[str, Any]) -> Dict[str, Any]:
    """Make a phone call to a sim (works for sims not on lot)."""
    import services
    import sims4.resources
    from interactions.context import InteractionContext
    from interactions.priority import Priority

    target_id = request.get('target_id')
    if not target_id:
        return {'error': 'Missing target_id'}

    # Get client and active sim
    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client found'}

    sim_info = client.active_sim_info
    if sim_info is None or not sim_info.is_instanced():
        return {'error': 'Active sim not available'}

    sim = sim_info.get_sim_instance()

    # Get target sim_info (doesn't need to be instanced for phone calls)
    sim_info_manager = services.sim_info_manager()
    target_sim_info = sim_info_manager.get(target_id)
    if target_sim_info is None:
        return {'error': f'Sim {target_id} not found'}

    # Get phone_Chat interaction (ID 13784)
    affordance_manager = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    phone_chat = affordance_manager.get(13784)
    if phone_chat is None:
        return {'error': 'phone_Chat interaction not found'}

    # Create context with target_sim_id for phone calls
    context = InteractionContext(
        sim,
        InteractionContext.SOURCE_SCRIPT_WITH_USER_INTENT,
        Priority.High,
        client=client,
        target_sim_id=target_id
    )

    # For phone interactions to non-instanced sims:
    # - Use target instance if available, otherwise use caller sim
    # - Pass picked_item_ids with target sim_id (this is the key!)
    target_instance = target_sim_info.get_sim_instance() if target_sim_info.is_instanced() else None
    target_object = target_instance or sim

    result = sim.push_super_affordance(
        phone_chat,
        target_object,
        context,
        picked_item_ids={target_id}
    )

    if result:
        target_name = f'{target_sim_info.first_name} {target_sim_info.last_name}'
        console_log(f"phone call: {sim_info.first_name} -> {target_name}")
        return {
            'success': True,
            'target': target_name,
            'target_id': target_id,
        }
    else:
        return {'error': f'Failed to start call: {result}'}


def handle_chain(request: Dict[str, Any]) -> Dict[str, Any]:
    """
    Chain a sequence of interactions with automatic follow-up.

    For social interactions: pushes super first, then registers callback
    to push mixers when the super starts (mixers need active social context).

    Request:
        sequence: List of interaction names/IDs
        target_id: Target sim/object ID
        socket: (optional) Socket to send status updates to
    """
    from simctl.events import register_callback

    sequence = request.get('sequence', [])
    target_id = request.get('target_id')
    socket = request.get('socket')

    if not sequence:
        return {'error': 'Empty sequence'}

    # Resolve each interaction in sequence to ID
    resolved = []
    for item in sequence:
        if isinstance(item, int):
            resolved.append({'id': item, 'name': str(item)})
        else:
            # Search for interaction by name
            search_result = handle_search_interactions({'query': item, 'limit': 1, 'exact': True})
            matches = search_result.get('interactions', [])
            if not matches:
                # Try non-exact
                search_result = handle_search_interactions({'query': item, 'limit': 1})
                matches = search_result.get('interactions', [])
            if not matches:
                return {'error': f"Interaction '{item}' not found"}
            resolved.append({'id': matches[0]['id'], 'name': matches[0]['name']})

    if not resolved:
        return {'error': 'No valid interactions in sequence'}

    # Push first interaction immediately
    first = resolved[0]
    console_log(f"chain: pushing first interaction: {first['name']}")
    push_result = handle_push_interaction({
        'interaction_id': first['id'],
        'target_id': target_id
    })

    if not push_result.get('success'):
        return {'error': f"Failed to push {first['name']}: {push_result.get('error')}"}

    pushed = [first['name']]

    # Chain remaining interactions: each triggers on COMPLETE of the previous
    # This ensures has_met is set before social mixers that require it
    if len(resolved) > 1:
        remaining = resolved[1:]

        # First remaining triggers on START of super (to get social context)
        # But subsequent ones trigger on COMPLETE of previous (for has_met etc)
        first_remaining = remaining[0]
        console_log(f"chain: {first_remaining['name']} on start of {first['name']}")
        register_callback(
            event_type='InteractionStart',
            action={
                'type': 'push',
                'interaction_id': first_remaining['id'],
                'interaction_name': first_remaining['name'],
                'target_id': target_id
            },
            filter_data={'interaction': f"*{first['name']}*"},
            socket=socket
        )
        pushed.append(f"{first_remaining['name']} (on start)")

        # Remaining interactions chain on COMPLETE of previous
        for i, item in enumerate(remaining[1:], start=1):
            prev = remaining[i - 1]
            console_log(f"chain: {item['name']} on complete of {prev['name']}")
            register_callback(
                event_type='InteractionComplete',
                action={
                    'type': 'push',
                    'interaction_id': item['id'],
                    'interaction_name': item['name'],
                    'target_id': target_id
                },
                filter_data={'interaction': f"*{prev['name']}*"},
                socket=socket
            )
            pushed.append(f"{item['name']} (on complete)")

    return {
        'success': True,
        'pushed': pushed,
        'total': len(resolved),
        'queued': len(pushed)
    }


def handle_get_whims(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get current whims for a sim."""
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

    if sim_info is None:
        return {'error': 'Sim not found'}

    whim_tracker = sim_info.whim_tracker
    if whim_tracker is None:
        return {'error': 'No whim tracker (NPC sims do not have whims)'}

    whims = []
    for slot in whim_tracker.slots_gen():
        if slot.is_empty():
            continue

        whim = slot.whim
        goal = slot.goal_instance

        whim_data = {
            'whim_id': whim.guid64 if hasattr(whim, 'guid64') else None,
            'whim_name': whim.__name__,
            'goal_id': goal.guid64 if hasattr(goal, 'guid64') else None,
            'score': whim_tracker.get_score_for_whim(goal.score) if goal else 0,
            'locked': slot.is_locked(),
        }

        # Get display name - try tuning_blueprint name first (most specific)
        # (LocalizedString.hash requires C++ string table lookup we don't have)
        try:
            display = None
            # tuning_blueprint has the specific tuning name like "whim_MakeAFriend_Actor"
            if hasattr(goal, 'tuning_blueprint') and goal.tuning_blueprint:
                display = goal.tuning_blueprint.__name__
            # Fallback to goal class
            if not display:
                display = goal.__class__.__name__
            # Strip common prefixes for cleaner display
            for prefix in ('SituationGoal', 'Goal', 'whim_', 'Whim_'):
                if display.startswith(prefix):
                    display = display[len(prefix):]
            whim_data['display_name'] = display or whim.__name__
        except Exception:
            whim_data['display_name'] = whim.__name__

        # Get whim type (LONG_TERM, SHORT_TERM, REACTIONARY, CONFRONTATION)
        if hasattr(whim, 'type'):
            whim_data['type'] = whim.type.name if hasattr(whim.type, 'name') else str(whim.type)

        # Get progress if multi-iteration goal
        if goal and hasattr(goal, 'max_iterations') and goal.max_iterations > 1:
            whim_data['progress'] = goal.completed_iterations
            whim_data['max_progress'] = goal.max_iterations

        # Get target sim if any
        try:
            target_sim_info = goal.get_required_target_sim_info()
            if target_sim_info:
                whim_data['target_sim'] = f'{target_sim_info.first_name} {target_sim_info.last_name}'
                whim_data['target_sim_id'] = target_sim_info.sim_id
        except Exception:
            pass

        # Note: fluff_description is also a LocalizedString, skip it
        # (would need C++ string table lookup)

        whims.append(whim_data)

    return {
        'sim_id': sim_info.sim_id,
        'sim_name': f'{sim_info.first_name} {sim_info.last_name}',
        'whims': whims,
        'count': len(whims)
    }


def handle_debug_events(request: Dict[str, Any]) -> Dict[str, Any]:
    """Debug event system state."""
    import services
    from simctl import simctl_server
    from simctl.events import get_watchers

    result = {
        'handler_exists': hasattr(simctl_server, '_event_handler'),
        'handler_is_none': getattr(simctl_server, '_event_handler', None) is None,
        'watcher_count': len(get_watchers()),
    }

    if hasattr(simctl_server, '_event_handler') and simctl_server._event_handler is not None:
        handler = simctl_server._event_handler
        result['handler_id'] = id(handler)
        result['handler_class'] = handler.__class__.__name__

        # Check if registered with event manager
        try:
            from event_testing.test_events import TestEvent
            em = services.get_event_manager()
            if em:
                result['em_exists'] = True
                # Check if our handler is in the callback map for InteractionStart
                key = (TestEvent.InteractionStart, None)
                if hasattr(em, '_test_event_callback_map'):
                    handlers_for_event = em._test_event_callback_map.get(key, set())
                    result['handlers_registered'] = len(handlers_for_event)
                    result['our_handler_registered'] = handler in handlers_for_event
                    # List all handler IDs to see if there are stale ones
                    result['all_handler_ids'] = [id(h) for h in handlers_for_event]
        except Exception as e:
            result['em_error'] = str(e)

    return result


def handle_reload(request: Dict[str, Any]) -> Dict[str, Any]:
    """
    Reload simctl modules from source files.

    Request:
        module: (optional) Specific module to reload, or all if not specified

    Reload happens on next poll cycle (after response sent) so socket stays alive.
    """
    from simctl.simctl_server import schedule_reload

    module_name = request.get('module')

    if module_name:
        schedule_reload([module_name])
        return {'success': True, 'scheduled': [module_name]}
    else:
        schedule_reload()  # All modules
        return {'success': True, 'scheduled': ['reloadtest', 'events', 'handlers']}


def handle_debug_dialog(request: Dict[str, Any]) -> Dict[str, Any]:
    """Debug: dump picker row attributes."""
    import services

    ui_dialog_service = services.ui_dialog_service()
    if not ui_dialog_service:
        return {'error': 'No UI dialog service'}

    active_dialogs = getattr(ui_dialog_service, '_active_dialogs', {})
    if not active_dialogs:
        return {'error': 'No active dialogs'}

    result = []
    for dialog_id, dialog in active_dialogs.items():
        dialog_info = {
            'id': dialog_id,
            'type': dialog.__class__.__name__,
            'attrs': [a for a in dir(dialog) if not a.startswith('_')],
        }

        rows = getattr(dialog, 'picker_rows', None) or getattr(dialog, '_picker_rows', None)
        if rows:
            row_infos = []
            for idx, row in enumerate(rows):
                row_info = {
                    'index': idx,
                    'type': row.__class__.__name__,
                    'attrs': [a for a in dir(row) if not a.startswith('_')],
                }
                # Dump key attributes
                for attr in ['name', 'tag', 'sim_id', 'sim_info', 'option_id', 'row_description']:
                    if hasattr(row, attr):
                        val = getattr(row, attr)
                        if val is not None:
                            row_info[attr] = repr(val)[:100]
                row_infos.append(row_info)
            dialog_info['rows'] = row_infos

        result.append(dialog_info)

    return {'dialogs': result}


def handle_get_inventory(request: Dict[str, Any]) -> Dict[str, Any]:
    """Get the active sim's inventory contents."""
    import services

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client available'}

    sim = client.active_sim
    if sim is None:
        return {'error': 'No active sim'}

    sim_info = sim.sim_info
    inventory = sim_info.inventory_component if hasattr(sim_info, 'inventory_component') else None
    if inventory is None:
        # Try getting from sim instance
        inventory = sim.inventory_component if hasattr(sim, 'inventory_component') else None

    if inventory is None:
        return {'error': 'No inventory component found'}

    items = []
    for obj in inventory:
        item_data = {
            'id': obj.id,
            'name': obj.__class__.__name__,
            'definition': obj.definition.name if hasattr(obj, 'definition') and obj.definition else None,
        }
        # Get catalog name if available
        if hasattr(obj, 'catalog_name'):
            item_data['catalog_name'] = str(obj.catalog_name)
        # Get value if available
        if hasattr(obj, 'current_value'):
            item_data['value'] = obj.current_value
        elif hasattr(obj, 'catalog_value'):
            item_data['value'] = obj.catalog_value

        items.append(item_data)

    return {'items': items, 'count': len(items)}


def handle_sell_inventory(request: Dict[str, Any]) -> Dict[str, Any]:
    """Sell an item from inventory by name or id."""
    import services

    item_query = request.get('item')
    if not item_query:
        return {'error': 'No item specified'}

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client available'}

    sim = client.active_sim
    if sim is None:
        return {'error': 'No active sim'}

    sim_info = sim.sim_info
    inventory = sim_info.inventory_component if hasattr(sim_info, 'inventory_component') else None
    if inventory is None:
        inventory = sim.inventory_component if hasattr(sim, 'inventory_component') else None

    if inventory is None:
        return {'error': 'No inventory component found'}

    # Find the item
    target_obj = None
    query_lower = str(item_query).lower()

    for obj in inventory:
        # Match by id
        if str(obj.id) == str(item_query):
            target_obj = obj
            break
        # Match by name
        if query_lower in obj.__class__.__name__.lower():
            target_obj = obj
            break
        # Match by definition name
        if hasattr(obj, 'definition') and obj.definition:
            if query_lower in obj.definition.name.lower():
                target_obj = obj
                break

    if target_obj is None:
        return {'error': f'Item not found: {item_query}'}

    # Get value before selling
    value = 0
    if hasattr(target_obj, 'current_value'):
        value = target_obj.current_value
    elif hasattr(target_obj, 'catalog_value'):
        value = target_obj.catalog_value

    item_name = target_obj.__class__.__name__

    # Try to sell it
    try:
        # Method 1: Use the sell interaction
        from interactions.utils.death import sell_object
        sell_object(target_obj, sim_info.household)
        return {'success': True, 'item': item_name, 'value': value}
    except Exception:
        pass

    try:
        # Method 2: Remove from inventory and add funds
        inventory.try_remove_object_by_id(target_obj.id)
        if value > 0:
            sim_info.household.funds.add(value, 0, sim_info)
        target_obj.destroy()
        return {'success': True, 'item': item_name, 'value': value}
    except Exception as e:
        return {'error': f'Failed to sell: {e}'}


def handle_breed_frogs(request: Dict[str, Any]) -> Dict[str, Any]:
    """Breed two frogs from inventory."""
    import services

    frog1_query = request.get('frog1')
    frog2_query = request.get('frog2')

    if not frog1_query or not frog2_query:
        return {'error': 'Must specify frog1 and frog2'}

    client = services.client_manager().get_first_client()
    if client is None:
        return {'error': 'No client available'}

    sim = client.active_sim
    if sim is None:
        return {'error': 'No active sim'}

    sim_info = sim.sim_info
    inventory = sim_info.inventory_component if hasattr(sim_info, 'inventory_component') else None
    if inventory is None:
        inventory = sim.inventory_component if hasattr(sim, 'inventory_component') else None

    if inventory is None:
        return {'error': 'No inventory component found'}

    # Find both frogs
    def find_frog(query, exclude_id=None):
        query_lower = str(query).lower()
        for obj in inventory:
            if exclude_id and obj.id == exclude_id:
                continue
            # Must be a frog
            if 'frog' not in obj.__class__.__name__.lower():
                continue
            # Match by id
            if str(obj.id) == str(query):
                return obj
            # Match by name
            if query_lower in obj.__class__.__name__.lower():
                return obj
        return None

    frog1 = find_frog(frog1_query)
    if frog1 is None:
        return {'error': f'Frog not found: {frog1_query}'}

    frog2 = find_frog(frog2_query, exclude_id=frog1.id)
    if frog2 is None:
        return {'error': f'Second frog not found: {frog2_query}'}

    frog1_name = frog1.__class__.__name__
    frog2_name = frog2.__class__.__name__

    # Try to breed them
    try:
        # Check breeding cooldown
        cooldown_value = None
        for stat in sim_info.commodity_tracker:
            if 'FrogBreedingCooldown' in stat.__class__.__name__:
                cooldown_value = stat.get_value()
                break

        if cooldown_value and cooldown_value > 0:
            return {'error': f'Breeding on cooldown ({cooldown_value:.0f}% remaining)'}

        # Look up the breed interaction
        from sims4.resources import Types
        import sims4.resources

        breed_id = 39842  # Collection_Breed_Frogs
        affordance_manager = services.get_instance_manager(Types.INTERACTION)
        breed_affordance = affordance_manager.get(breed_id)

        if breed_affordance is None:
            return {'error': 'Could not find breed interaction'}

        # Create context and enqueue
        from interactions.context import InteractionContext, QueueInsertStrategy
        from interactions.priority import Priority
        context = InteractionContext(
            sim,
            InteractionContext.SOURCE_PIE_MENU,
            Priority.High,
            insert_strategy=QueueInsertStrategy.LAST
        )

        # The breed interaction takes two frogs as picked items
        # Try with picked_item_ids which is how picker interactions work
        console_log(f"Attempting to breed {frog1_name} (id={frog1.id}) with {frog2_name} (id={frog2.id})")

        result = sim.push_super_affordance(
            breed_affordance,
            frog1,
            context,
            picked_item_ids=[frog2.id]
        )

        console_log(f"push_super_affordance result: {result}")

        if result:
            return {
                'success': True,
                'frog1': frog1_name,
                'frog2': frog2_name,
                'message': 'Breeding queued'
            }
        else:
            return {'error': f'Failed to queue breeding: {result}'}

    except Exception as e:
        console_log(f"breed_frogs error: {e}")
        return {'error': f'Failed to breed: {e}'}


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
    'get_time': handle_get_time,
    'get_mood': handle_get_mood,
    'get_relationships': handle_get_relationships,
    'get_speed': handle_get_speed,
    'set_speed': handle_set_speed,
    'get_dialog': handle_get_dialog,
    'dialog_select': handle_dialog_select,
    'list_careers': handle_list_careers,
    'select_career': handle_select_career,
    'phone_call': handle_phone_call,
    'list_lots': handle_list_lots,
    'travel': handle_travel,
    'chain': handle_chain,
    'get_whims': handle_get_whims,
    'reload': handle_reload,
    'debug_events': handle_debug_events,
    'debug_dialog': handle_debug_dialog,
    'get_inventory': handle_get_inventory,
    'sell_inventory': handle_sell_inventory,
    'breed_frogs': handle_breed_frogs,
}
