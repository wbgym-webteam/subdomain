# subdomain\src\app\module_status.py
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "module_status.json")
MODULE_NAMES = ("TdW", "SmS", "PT")


def is_module_active(name):
    """Whether students may use a module ("PT", "TdW" or "SmS"). If in doubt, they may not."""
    try:
        with open(_PATH, "r") as f:
            return json.load(f)["modules"].get(name) == "active"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def ensure_module_status():
    """Create the status file if it is missing, and add modules it does not know yet.

    The file is not in Git, because it belongs to the server: switching a module changes
    it, and a deployment must neither fail because of that nor open or close a module.
    """
    try:
        with open(_PATH, "r") as f:
            data = json.load(f)
        modules = data["modules"]
        missing = [name for name in MODULE_NAMES if name not in modules]
    except FileNotFoundError:
        data = {"modules": {}}
        modules, missing = data["modules"], MODULE_NAMES
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"WARNING: {_PATH} can't be read, please check it: {e}")
        return

    if missing:
        modules.update({name: "inactive" for name in missing})
        os.makedirs(os.path.dirname(_PATH), exist_ok=True)
        # Replace it in one step, because several workers start at the same time
        tmp = f"{_PATH}.{os.getpid()}.tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=4)
        os.replace(tmp, _PATH)
