"""One number for what a file of arrays holds. Not over the file itself: a zip carries the time it was written."""
import hashlib

import numpy as np


def digest(path):
    found = hashlib.sha256()
    with np.load(path) as data:
        for name in sorted(data.files):
            array = data[name]
            found.update(f"{name} {array.dtype.str} {array.shape}".encode())
            found.update(np.ascontiguousarray(array).tobytes())
    return found.hexdigest()[:16]
