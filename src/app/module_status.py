# subdomain\src\app\module_status.py
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "module_status.json")


def is_module_active(name):
    """Whether students may use a module ("PT", "TdW" or "SmS"). If in doubt, they may not."""
    try:
        with open(_PATH, "r") as f:
            return json.load(f)["modules"].get(name) == "active"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
