"""Bounded buffered JSON-array writer; output matches compact json.dumps(list)."""
import json
from pathlib import Path

# Reuse encoder configuration for every row; encoding and key order are unchanged.
_ENCODE=json.JSONEncoder(ensure_ascii=False,separators=(',',':')).encode

class JsonShards:
    def __init__(self,directory,buckets,buffer_bytes=16*1024):
        if buckets<1 or buffer_bytes<1: raise ValueError('invalid shard limits')
        self.directory=Path(directory)
        self.buckets=buckets
        self.buffer_bytes=buffer_bytes
        self.buffers={}
        self.finished=False

    def _path(self,bucket):
        return self.directory/f'{bucket}.json'

    def _flush(self,bucket):
        buf=self.buffers[bucket]
        if buf:
            with self._path(bucket).open('ab') as f: f.write(buf)
            buf.clear()

    def add(self,bucket,row):
        if self.finished or type(bucket) is not int or not 0<=bucket<self.buckets:
            raise ValueError('invalid or closed shard')
        encoded=_ENCODE(row).encode('utf-8')
        first=bucket not in self.buffers
        buf=self.buffers.setdefault(bucket,bytearray())
        prefix=b'[' if first else b','
        if len(buf)+1+len(encoded)>self.buffer_bytes:
            self._flush(bucket)
            if len(encoded)+1>self.buffer_bytes:
                with self._path(bucket).open('ab') as f:
                    f.write(prefix);f.write(encoded)
                return
        buf.extend(prefix);buf.extend(encoded)

    def finish(self):
        if self.finished: raise ValueError('shards already finished')
        for bucket in self.buffers:
            self._flush(bucket)
            with self._path(bucket).open('ab') as f: f.write(b']')
        self.buffers.clear()
        self.finished=True
