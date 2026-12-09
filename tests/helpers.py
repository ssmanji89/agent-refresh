import json, os, tempfile


def msg(role, text, **kw):
    return json.dumps({"message": {"role": role, "content": [{"type": "text", "text": text}]}, **kw})


def usage(tokens, side=False, model="claude-opus-5-5"):
    return json.dumps({"isSidechain": side, "message": {"role": "assistant", "model": model, "usage": {
        "input_tokens": 2, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": tokens - 1002}}})


def write(lines, path=None):
    """Write transcript lines to a temp file (or path) and return the path."""
    if path is None:
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)
    with open(path, "w") as f:
        f.write("".join(ln + "\n" for ln in lines))
    return path


def append(path, *lines):
    with open(path, "a") as f:
        f.write("".join(ln + "\n" for ln in lines))
