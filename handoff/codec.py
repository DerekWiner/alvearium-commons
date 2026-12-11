"""Stable JSON byte representation shared by the broker and file exchange."""
import hashlib
import json

REVIEW_METHOD = "codex.local.sqlite.v1"


def encode(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(encode(value))
