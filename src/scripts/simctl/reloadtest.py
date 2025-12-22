"""
Simple module to test hot reload.
Change MESSAGE and reload to verify it works.
"""

MESSAGE = "Hello World v1"


def get_message():
    return MESSAGE


def test_reload():
    """Called by simctl.testreload command."""
    return {'message': get_message(), 'version': 1}
