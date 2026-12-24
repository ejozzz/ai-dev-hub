_COMMANDS = {}


def register_command(name, fn):
    """Register a CLI command handler."""
    _COMMANDS[name] = fn
    return fn
