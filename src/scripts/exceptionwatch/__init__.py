# Exception Watch - monitors for new lastException files
# Auto-starts on zone load via injection

import services
from sims4.utils import exception_protected

_started = False


@exception_protected
def _on_zone_load(zone):
    """Called when zone finishes loading."""
    global _started
    if _started:
        return
    _started = True

    from exceptionwatch.watcher import start_watching
    start_watching()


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
