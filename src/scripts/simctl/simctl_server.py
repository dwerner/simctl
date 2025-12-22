"""
Non-blocking TCP server using selectors.

Runs on game thread via alarm callbacks - no threading required.
"""
from __future__ import annotations

import json
import selectors
import socket
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

# Log file path - in the user data directory
def _get_log_path() -> Path:
    """Get log file path, handling running from zip."""
    try:
        import paths
        return Path(paths.get_user_dir()) / "simctl.log"
    except Exception:
        # Fallback
        return Path.home() / "Documents" / "Electronic Arts" / "The Sims 4" / "simctl.log"

LOG_FILE = _get_log_path()


def log(msg: str) -> None:
    """Log a message to both file and game console."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    formatted = f"[{timestamp}] {msg}"

    # Write to log file
    try:
        with open(LOG_FILE, "a") as f:
            f.write(f"{formatted}\n")
            f.flush()
    except Exception:
        pass

    # Write to game console
    try:
        import services
        import sims4.commands
        client = services.client_manager().get_first_client()
        if client:
            output = sims4.commands.CheatOutput(client.id)
            output(f"[simctl] {msg}")
    except Exception:
        pass

# Type alias for request handlers
Handler = Callable[[Dict[str, Any]], Dict[str, Any]]


class SimControlServer:
    """Non-blocking TCP server for sim control."""

    def __init__(self, host: str = '127.0.0.1', port: int = 8888):
        self.host = host
        self.port = port
        self.selector: Optional[selectors.DefaultSelector] = None
        self.server_sock: Optional[socket.socket] = None
        self.handlers: Dict[str, Handler] = {}
        self.running = False
        self._buffers: Dict[socket.socket, bytes] = {}

    def register_handler(self, action: str, handler: Handler) -> None:
        """Register a handler for an action type."""
        self.handlers[action] = handler

    def start(self) -> bool:
        """Start the server. Returns True on success."""
        if self.running:
            return True

        try:
            log(f"Starting server on {self.host}:{self.port}")
            self.selector = selectors.DefaultSelector()
            self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_sock.setblocking(False)
            self.server_sock.bind((self.host, self.port))
            self.server_sock.listen(5)
            self.selector.register(self.server_sock, selectors.EVENT_READ, data=None)
            self.running = True
            log("Server started successfully")
            return True
        except Exception as e:
            log(f"Failed to start: {e}")
            self._cleanup()
            raise

    def stop(self) -> None:
        """Stop the server."""
        self.running = False
        self._cleanup()

    def _cleanup(self) -> None:
        """Clean up sockets and selector."""
        if self.selector:
            for key in list(self.selector.get_map().values()):
                try:
                    self.selector.unregister(key.fileobj)
                    key.fileobj.close()
                except Exception:
                    pass
            self.selector.close()
            self.selector = None
        self.server_sock = None
        self._buffers.clear()

    def poll(self) -> None:
        """
        Poll for events. Call this frequently from game alarm.

        Non-blocking - returns immediately if no events.
        """
        if not self.running or not self.selector:
            return

        # Non-blocking select
        events = self.selector.select(timeout=0)

        for key, mask in events:
            if key.data is None:
                # Server socket - accept new connection
                self._accept(key.fileobj)
            else:
                # Client socket - handle data
                self._handle_client(key, mask)

    def _accept(self, sock: socket.socket) -> None:
        """Accept a new client connection."""
        try:
            conn, addr = sock.accept()
            conn.setblocking(False)
            self.selector.register(conn, selectors.EVENT_READ, data=addr)
            self._buffers[conn] = b''
            log(f"Client connected from {addr[0]}:{addr[1]}")
        except Exception as e:
            log(f"Accept error: {e}")

    def _handle_client(self, key: selectors.SelectorKey, mask: int) -> None:
        """Handle client socket events."""
        sock = key.fileobj

        if mask & selectors.EVENT_READ:
            try:
                data = sock.recv(4096)
                if data:
                    self._buffers[sock] = self._buffers.get(sock, b'') + data
                    self._process_buffer(sock)
                else:
                    # Connection closed
                    self._close_client(sock)
            except (ConnectionResetError, BrokenPipeError):
                self._close_client(sock)
            except Exception:
                self._close_client(sock)

    def _process_buffer(self, sock: socket.socket) -> None:
        """Process complete messages from buffer."""
        buf = self._buffers.get(sock, b'')

        # Protocol: newline-delimited JSON
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            self._buffers[sock] = buf

            if line.strip():
                response = self._handle_request(line, sock)
                if response is not None:  # None means don't respond (watch mode)
                    self._send_response(sock, response)

    def _handle_request(self, data: bytes, sock: socket.socket = None) -> Optional[Dict[str, Any]]:
        """Parse and handle a request. Returns None for watch mode (no response)."""
        try:
            request = json.loads(data.decode('utf-8'))
        except json.JSONDecodeError as e:
            log(f"Invalid JSON: {e}")
            return {'error': f'Invalid JSON: {e}'}

        action = request.get('action')
        if not action:
            log("Request missing action field")
            return {'error': 'Missing "action" field'}

        # Special handling for watch mode
        if action == 'watch':
            log("Client entering watch mode")
            from simctl.events import add_watcher
            add_watcher(sock)
            # Send acknowledgment, then keep connection open
            self._send_response(sock, {'watching': True})
            return None  # Don't send another response

        log(f"Request: {action}")
        handler = self.handlers.get(action)
        if not handler:
            log(f"Unknown action: {action}")
            return {'error': f'Unknown action: {action}', 'available': list(self.handlers.keys())}

        try:
            result = handler(request)
            log(f"Response: {action} -> ok")
            return result
        except Exception as e:
            log(f"Handler error: {action} -> {e}")
            return {'error': f'Handler error: {e}'}

    def _send_response(self, sock: socket.socket, response: Dict[str, Any]) -> None:
        """Send JSON response to client."""
        try:
            data = json.dumps(response) + '\n'
            sock.sendall(data.encode('utf-8'))
        except Exception:
            self._close_client(sock)

    def _close_client(self, sock: socket.socket) -> None:
        """Close a client connection."""
        # Get address for logging before we lose it
        addr = "unknown"
        try:
            key = self.selector.get_key(sock)
            if key and key.data:
                addr = f"{key.data[0]}:{key.data[1]}"
        except Exception:
            pass

        log(f"Client disconnected: {addr}")

        # Remove from watchers if watching
        try:
            from simctl.events import remove_watcher
            remove_watcher(sock)
        except Exception:
            pass
        try:
            self.selector.unregister(sock)
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass
        self._buffers.pop(sock, None)


# Global server instance
_server: Optional[SimControlServer] = None

# Pending reload request - processed after response sent
_pending_reload: Optional[Dict[str, Any]] = None


def get_server() -> SimControlServer:
    """Get or create the global server instance."""
    global _server
    if _server is None:
        _server = SimControlServer()
    return _server


def schedule_reload(modules: list = None) -> None:
    """Schedule a reload to happen on next poll (after response sent)."""
    global _pending_reload
    _pending_reload = {'modules': modules or ['reloadtest', 'events', 'handlers']}


def process_pending_reload() -> Optional[Dict[str, Any]]:
    """Process pending reload if any. Returns result or None."""
    global _pending_reload
    if _pending_reload is None:
        return None

    modules = _pending_reload.get('modules', [])
    _pending_reload = None

    import sys
    import os

    dev_path = "/home/dan/Development/sims4/src/scripts/simctl"
    reloaded = []
    errors = []

    for name in modules:
        full_name = f"simctl.{name}"
        source_file = os.path.join(dev_path, f"{name}.py")

        if not os.path.exists(source_file):
            errors.append(f"Source not found: {source_file}")
            continue

        try:
            with open(source_file, 'r') as f:
                source = f.read()

            code = compile(source, source_file, 'exec')

            if full_name in sys.modules:
                module = sys.modules[full_name]
                module.__dict__.clear()
                module.__dict__['__name__'] = full_name
                module.__dict__['__file__'] = source_file
                exec(code, module.__dict__)
                reloaded.append(full_name)
                log(f"Reloaded: {full_name}")
            else:
                errors.append(f"Module {full_name} not loaded")
        except Exception as e:
            errors.append(f"Failed to reload {full_name}: {e}")
            log(f"Reload error: {e}")

    # Re-init event hooks after reload
    try:
        from simctl.events import init_event_hooks
        init_event_hooks()
        log("Event hooks re-initialized")
    except Exception as e:
        errors.append(f"Failed to init event hooks: {e}")

    # Re-register handlers
    try:
        from simctl.handlers import HANDLERS
        server = get_server()
        for action, handler in HANDLERS.items():
            server.register_handler(action, handler)
        log(f"Re-registered {len(HANDLERS)} handlers")
    except Exception as e:
        errors.append(f"Failed to re-register handlers: {e}")

    return {'reloaded': reloaded, 'errors': errors}
