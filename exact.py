"""Build one literal edit command. Only the sandbox process accesses the file."""

TOOL = {"type": "function", "function": {
    "name": "edit",
    "description": ("Replace exact text in an existing UTF-8 file (1 MiB max). "
                    "Copy old exactly, including whitespace. Include context to make it unique. "
                    "Use all=true only for intentional, non-overlapping repeated matches."),
    "parameters": {"type": "object", "properties": {
        "path": {"type": "string", "description": "Relative path without symlinks or . or .. segments."},
        "old": {"type": "string", "minLength": 1},
        "new": {"type": "string", "description": "Literal replacement. Empty deletes the match."},
        "all": {"type": "boolean"}},
        "required": ["path", "old", "new"], "additionalProperties": False}
}}


def command(args):
    fields = ("path", "old", "new")
    if (not isinstance(args, dict) or set(args) - {*fields, "all"}
            or not isinstance(args.get("all", False), bool)
            or any(type(args.get(k)) is not str or "\0" in args[k] for k in fields)):
        raise ValueError("edit requires path, old, new strings without NUL and optional boolean all")
    path, old, new = (args[k] for k in fields)
    if any(part in ("", ".", "..") for part in path.split("/")):
        raise ValueError("use a relative path without empty, . or .. segments")
    if not old or old == new:
        raise ValueError("old must be nonempty and different from new")
    if sum(len(s.encode()) for s in (path, old, new)) > 96000:
        raise ValueError("edit too large")
    # ASCII repr keeps strings on one physical line in the quoted heredoc.
    values = ascii((path, old, new, args.get("all", False)))
    script = "python3 -IBS - <<'PY'\npath, old, new, many = " + values + _EDIT + "PY\n"
    if len(script) > 96000:
        raise ValueError("edit too large")
    return script


_EDIT = r"""
import os, stat, sys

limit = 1 << 20

def fail(reason):
    sys.exit("edit: " + reason)

def edit():
    *dirs, name = path.split("/")
    for part in dirs:
        fd = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchdir(fd)
        finally:
            os.close(fd)
    info = os.lstat(name)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o7000:
        fail("expected a regular file without links or special mode bits")
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        fail("file exceeds 1 MiB")
    if b"\0" in data:
        fail("file contains NUL")
    text = data.decode()
    first = text.find(old)
    if first < 0:
        fail("no exact match. Re-read the file and copy whitespace exactly")
    count, pos = 1, first
    while (nxt := text.find(old, pos + 1)) >= 0:
        if nxt < pos + len(old):
            fail("overlapping matches. Include more context")
        if not many:
            fail("multiple matches. Include more context or use all=true")
        count += 1
        pos = nxt
    if len(data) + count * (len(new.encode()) - len(old.encode())) > limit:
        fail("result exceeds 1 MiB")
    result = text.replace(old, new).encode()
    tmp = ".edit-" + os.urandom(12).hex()
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(result)
            f.flush()
            os.fchmod(f.fileno(), stat.S_IMODE(info.st_mode))
        current = os.lstat(name)
        if not os.path.samestat(info, current) or current.st_ctime_ns != info.st_ctime_ns:
            fail("file changed while editing. Re-read it")
        os.replace(tmp, name)
    except BaseException:
        os.unlink(tmp)
        raise
    common = len(os.path.commonprefix((old, new)))
    start = max(0, common - 40)
    print("Replaced %d occurrence(s), first change on line %d" % (count, text.count("\n", 0, first + common) + 1))
    for sign, value in (("-", old), ("+", new)):
        print(sign, ("..." if start else "") + ascii(value[start:start+160])
              + ("..." if len(value) > start + 160 else ""))

try:
    edit()
except UnicodeError:
    fail("expected UTF-8 text")
except OSError as error:
    fail(error.strerror)
"""
