"""A byte-bounded LRU. Values are immutable serialized bytes, decoded per hit."""
from collections import OrderedDict
from threading import Lock
from time import monotonic
import pickle


class SerializedCache:
    def __init__(self, max_bytes=16*1024*1024, size=64):
        self.max_bytes, self.size = max_bytes, size
        self.entries, self.bytes, self.lock = OrderedDict(), 0, Lock()

    def get(self, key, mark, ttl):
        with self.lock:
            hit = self.entries.get(key)
            if hit is None:
                return None
            if hit[0] != mark or monotonic()-hit[1] >= ttl:
                self.bytes -= len(self.entries.pop(key)[2])
                return None
            self.entries.move_to_end(key)
            blob = hit[2]
        # Only this process's own memory is unpickled; DB bytes are JSON.
        return pickle.loads(blob)

    def put(self, key, mark, value):
        blob = pickle.dumps(value, protocol=5)
        with self.lock:
            if key in self.entries:
                self.bytes -= len(self.entries.pop(key)[2])
            if len(blob) > self.max_bytes:
                return
            while self.entries and (len(self.entries) >= self.size or self.bytes+len(blob) > self.max_bytes):
                self.bytes -= len(self.entries.popitem(last=False)[1][2])
            self.entries[key] = (mark, monotonic(), blob)
            self.bytes += len(blob)

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.bytes = 0
