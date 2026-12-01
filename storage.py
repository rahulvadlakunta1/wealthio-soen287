"""JSON-file storage (the course uses files/JSON, not SQL).

Each collection is one JSON file holding a list of records:
    data/users.json     -> [{"id": ..., "email": ..., "password_hash": ...}, ...]
    data/accounts.json  -> [{"id": ..., "user_id": ..., "name": ..., ...}, ...]

Two problems a naive version gets wrong, and how this one handles them:

1. Lost updates. Flask serves requests on several threads. If two requests
   both read accounts.json, each adds a record to its own copy and each writes
   the file back, the second write erases the first record. Fix: every
   read-change-write happens inside update(), which holds a lock for that file,
   so only one thread at a time can be inside it.

2. Half-written files. If the server stops in the middle of writing, the file
   is cut off and every later read fails. Fix: write to a temporary file, then
   os.replace() it over the real one. Replacing a file is atomic: a reader sees
   either the old file or the new one, never half of each.
"""
import json        # converts between Python lists/dicts and JSON text
import os          # file paths, creating the folder, os.replace
import tempfile    # makes the temporary file written before the swap
import threading   # Lock: lets only one thread at a time use a file
from contextlib import contextmanager  # turns update() into a `with` block

_locks = {}  # file path -> its Lock
_locks_guard = threading.Lock()  # protects _locks itself while a new lock is added


def _lock_for(path):
    # One lock per file, created the first time the file is used.
    with _locks_guard:
        if path not in _locks:
            _locks[path] = threading.Lock()
        return _locks[path]


def _path(data_dir, name):
    # "accounts" -> ".../data/accounts.json"
    return os.path.join(data_dir, name + ".json")


def _read(path):
    """The file's list of records, or [] if the file doesn't exist yet."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []  # no file yet = no records yet
    # A corrupt file raises json.JSONDecodeError on purpose: silently treating
    # it as empty would look like every user's data had disappeared.
    return data if isinstance(data, list) else []


def _write(path, records):
    """Save the list: write a temp file in the same folder, then swap it in."""
    os.makedirs(os.path.dirname(path), exist_ok=True)  # create data/ on first use
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)  # indent=2 keeps the file readable
        os.replace(tmp, path)  # the atomic swap
    except BaseException:
        os.remove(tmp)  # the write failed: delete the temp file, keep the old one
        raise


def read_all(data_dir, name):
    """Return every record in a collection (a copy; changing it saves nothing)."""
    path = _path(data_dir, name)
    with _lock_for(path):
        return _read(path)


@contextmanager
def update(data_dir, name):
    """Change a collection safely:

        with storage.update(data_dir, "accounts") as accounts:
            accounts.append(new_account)

    The list is saved when the with-block ends without an error. If the block
    raises, nothing is written.
    """
    path = _path(data_dir, name)
    with _lock_for(path):      # wait for any other thread using this file
        records = _read(path)
        yield records          # the code inside the `with` block runs here
        _write(path, records)  # then the changed list is saved
