"""Build a read-only, bounded search. Only the sandbox process sees the tree."""
import re

_SYMBOL = r"[A-Za-z_][A-Za-z_0-9]{0,63}"
TOOL = {"type": "function", "function": {
    "name": "callers",
    "description": ("Locate likely calls in source and tests by simple name. "
                    "Bounded source search. Inspect the results to confirm the caller and target."),
    "parameters": {"type": "object", "properties": {
        "symbol": {"type": "string", "pattern": "^" + _SYMBOL + "$"}},
        "required": ["symbol"], "additionalProperties": False}
}}


def command(args):
    if (not isinstance(args, dict) or set(args) != {"symbol"}
            or type(args["symbol"]) is not str or not re.fullmatch(_SYMBOL, args["symbol"])):
        raise ValueError("callers requires one symbol, a simple ASCII identifier of 1-64 characters")
    return "python3 -IBS - <<'PY'\nsymbol = " + ascii(args["symbol"]) + _SEARCH + "PY\n"


_SEARCH = r"""
import ast, itertools, os, re, stat, warnings
warnings.simplefilter('ignore', SyntaxWarning)

skip = set("vendor vendors third_party third-party node_modules bower_components deps "
           "site-packages venv __pycache__ generated __generated__ dist out build target coverage".split())
extensions = set("py js mjs cjs jsx ts mts cts tsx go rs rb java kt scala cs c cpp cc h hpp php swift".split())
ignore = re.compile(r"(?:^|[_.-])(?:min|bundle|generated|gen|pb|secrets?|credentials?)[_.-]|\.d\.ts$")
test = re.compile(r"(?:^|[/_.-])(?:__tests__|tests?|specs?)(?:[/_.-]|$)|(?:Test|Spec)s?\.")
# Consume common strings and comments before trying a call at the same position.
quoted = r'''(?:'(?:\\.|[^'\\])*(?:'|$)|"(?:\\.|[^"\\])*(?:"|$))'''
site = r"(?<![\w$])(" + symbol + r")(?:\?\.)?(?:<[^<>;()]{1,80}>)?\s*\("
hash_call = re.compile(quoted + "|#.*|" + site)
slash_call = re.compile(quoted + r"|//.*|/\*.*?(?:\*/|$)|" + site)
definition = re.compile(r"\b(?:def|class|function\s*\*?|func(?:\s*\([^)]*\))?|fn|fun)\s+$")
groups = {"source": [], "test": []}
entries, files, remaining = 16000, 4096, 16 << 20
limited = False

def search(parent, name, path, size):
    global files, remaining, limited
    if size > min(256 << 10, remaining):
        limited = True
        return
    files -= 1
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=parent), "rb") as f:
        data = f.read(size)
    remaining -= len(data)
    if b"\0" in data or symbol.encode() not in data:
        return
    if re.search(rb"(?i)@generated|code generated|auto-?generated|do not edit", data[:512]):
        return
    hits = groups["test" if test.search(path) else "source"]
    text = data.decode()
    lines = text.split("\n")
    first = len(hits)
    for number, pos in locations(name, text, lines):
        line = lines[number-1]
        if len(hits) >= 12 or len(hits) - first >= 3:
            limited = True
            return
        snippet = line[max(0, pos-40):pos+120].strip()
        hits.append(f"{path}:{number} " + "".join(c if ' ' <= c <= '~' else ' ' for c in snippet))

def locations(name, text, lines):
    if name.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            pass  # Files being edited can be syntactically incomplete.
        else:
            sites = set()
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                target = node.func
                if isinstance(target, ast.Name) and target.id == symbol:
                    sites.add(target.lineno)
                elif isinstance(target, ast.Attribute) and target.attr == symbol:
                    sites.add(target.end_lineno)
            for number in sorted(sites):
                yield number, max(0, lines[number-1].find(symbol))
            return
    call = hash_call if name.endswith((".py", ".rb")) else slash_call
    for number, line in enumerate(lines, 1):
        if symbol not in line or line.lstrip().startswith(("#", "//", "/*", "*")):
            continue
        for match in call.finditer(line):
            if not match[1]:
                continue
            pos = match.start()
            before = line[max(0, pos-160):pos]
            if definition.search(before):
                continue
            if not before.strip() and re.match(r"[^(){};]*\)\s*\{", line[match.end():match.end()+160]):
                continue
            yield number, pos
            break

def walk(parent=None, prefix="", depth=0):
    global entries, limited
    with os.scandir(parent) as directory:
        names = sorted(e.name for e in itertools.islice(directory, entries))
    entries -= len(names)
    if not entries:
        limited = True
    for name in names:
        if not files or not remaining or all(len(g) >= 12 for g in groups.values()):
            limited = True
            return
        path = prefix + name
        if name.startswith(".") or not path.isascii() or not path.isprintable():
            continue
        if len(path) > 160 or depth > 24:
            limited = True
            continue
        try:
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode) and name.lower() not in skip and entries:
                child = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                try:
                    walk(child, path + "/", depth+1)
                finally:
                    os.close(child)
            elif (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and "." in name
                  and name.lower().rpartition(".")[2] in extensions and not ignore.search(name.lower())):
                search(parent, name, path, info.st_size)
        except (OSError, UnicodeError):
            limited = True

walk()
print("Heuristic calls to", symbol, "- names may be unrelated and matches incomplete.")
for kind, hits in groups.items():
    print(kind + ":")
    print(*(hits or ["(none found)"]), sep="\n")
if limited:
    print("Partial results: scan or display limit reached, or files skipped.")
"""
