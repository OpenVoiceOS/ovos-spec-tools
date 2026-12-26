"""Compare the tables of the docs with the source text. Exit 1 on a difference.

The script imports the standard library only. It parses the package as an AST
and never imports it.
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "ovos_spec_tools"
DOCS = ROOT / "docs"

MODULES = {p.stem: ast.parse(p.read_text(encoding="utf-8")) for p in PKG.glob("*.py")}
failures = []


def compare(label, documented, expected):
    documented, expected = sorted(documented), sorted(expected)
    print(f"{label}: {len(documented)} documented, {len(expected)} in the source")
    for item in sorted(set(expected) - set(documented)):
        failures.append(f"{label}: not documented: {item}")
    for item in sorted(set(documented) - set(expected)):
        failures.append(f"{label}: not in the source: {item}")


def rows(page):
    """Each table body row of a page as a list of cells without backticks."""
    out, previous_was_table = [], False
    for line in (DOCS / page).read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            previous_was_table = False
            continue
        if previous_was_table and not set(line) <= set("|-: "):
            out.append([c.strip() for c in re.split(r"(?<!\\)\|", line.strip()[1:-1])])
        previous_was_table = True
    return out


def plain(cell):
    return cell.strip("`")


def ticked(text):
    return re.findall(r"`([^`]+)`", text)


def assigned(module, name):
    for node in MODULES[module].body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if any(getattr(t, "id", None) == name for t in targets):
            return node.value
    raise KeyError(f"{module}.{name}")


def strings(node):
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


# --- public names and signatures --------------------------------------------

imported = {}
for node in MODULES["__init__"].body:
    if isinstance(node, ast.ImportFrom):
        for alias in node.names:
            imported[alias.name] = node.module.split(".")[-1]


def literal_default(module, node):
    """A default as written, with the value of a literal constant of the module."""
    if isinstance(node, ast.Name):
        try:
            value = assigned(module, node.id)
        except KeyError:
            return node.id
        if isinstance(value, ast.Constant):
            return repr(value.value)
    return ast.unparse(node)


def signature(module, function, skip_first):
    args = function.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    parts = [a.arg + ("" if d is None else "=" + literal_default(module, d))
             for a, d in zip(positional, defaults)][1 if skip_first else 0:]
    if args.vararg:
        parts.append("*" + args.vararg.arg)
    elif args.kwonlyargs:
        parts.append("*")
    parts += [a.arg + ("" if d is None else "=" + literal_default(module, d))
              for a, d in zip(args.kwonlyargs, args.kw_defaults)]
    return ", ".join(parts)


def expected_call(name):
    """The Call cell for a name, or None when the source gives no signature."""
    owner, _, method = name.rpartition(".")
    module = imported.get(owner or name, "session" if owner == "SessionManager" else None)
    if module not in MODULES or module == "language":
        return None
    for node in MODULES[module].body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return f"{name}({signature(module, node, False)})"
        if not isinstance(node, ast.ClassDef) or node.name != (owner or name):
            continue
        functions = {f.name: f for f in node.body if isinstance(f, ast.FunctionDef)}
        if owner:
            if method not in functions:
                return "missing method"
            decorators = [ast.unparse(d) for d in functions[method].decorator_list]
            if "property" in decorators:
                return method
            return f"{method}({signature(module, functions[method], 'staticmethod' not in decorators)})"
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        if name == "SpecMessage" or name.startswith(("Malformed", "Unfilled")):
            return f"class {name}({bases})"
        if "__init__" in functions:
            return f"{name}({signature(module, functions['__init__'], True)})"
        fields = [ast.unparse(f.target) + ("" if f.value is None else "=" + ast.unparse(f.value))
                  for f in node.body if isinstance(f, ast.AnnAssign)]
        return f"{name}({', '.join(fields)})"
    if owner:
        return "missing class"
    value = assigned(module, name)
    if isinstance(value, ast.Constant):
        return repr(value.value)
    if isinstance(value, ast.Tuple):
        return repr(ast.literal_eval(value))
    return None


api = rows("api-reference.md")
api_names = {plain(r[0]) for r in api if "." not in plain(r[0])}
compare("api-reference.md names", api_names - {"SessionManager"}, imported)
checked = 0
for row in api:
    name, call = plain(row[0]), plain(row[1])
    expected = expected_call(name)
    if expected is None:
        continue
    # the constructor of Session has too many fields to list
    if name == "Session":
        continue
    checked += 1
    if call != expected:
        failures.append(f"api-reference.md {name}: page has {call!r}, source gives {expected!r}")
print(f"api-reference.md calls compared: {checked}")

compare("spec-traceability.md names", [plain(r[0]) for r in rows("spec-traceability.md")], imported)

# --- topics ------------------------------------------------------------------

members = {}
for node in MODULES["messages"].body:
    if isinstance(node, ast.ClassDef) and node.name == "SpecMessage":
        members = {s.targets[0].id: s.value.value for s in node.body if isinstance(s, ast.Assign)}

bus = rows("bus-namespaces.md")
compare("bus-namespaces.md SpecMessage members",
        [m for r in bus if len(r) == 2 and not r[0].startswith("`") for m in ticked(r[1])], members)

migration = assigned("messages", "MIGRATION_MAP")
reshaped = {k.value for k in assigned("messages", "MIGRATION_PAYLOAD_TRANSFORMS").keys}
compare("bus-namespaces.md legacy map",
        [f"{plain(r[0])} -> {plain(r[1])} {r[2]}" for r in bus if len(r) == 3 and r[2] in ("copied", "reshaped")],
        [f"{k.value} -> {v.attr} {'reshaped' if k.value in reshaped else 'copied'}"
         for k, v in zip(migration.keys, migration.values)])

for name in ("NON_SKILL_NAMESPACES", "RESERVED_INTENT_NAMES"):
    compare(f"bus-namespaces.md {name}",
            [m for r in bus if name in r[0] for m in ticked(r[1])],
            strings(assigned("intent_topics", name)))

# --- session fields -----------------------------------------------------------

session_fields = []
for name in ("SESSION1_OWNED_FIELDS", "_TRANSFORMER_FIELDS", "_LIST_OVERRIDE_FIELDS",
             "_OBJECT_OVERRIDE_FIELDS", "_HANDLER_FIELDS", "_STRING_OVERRIDE_FIELDS"):
    session_fields += strings(assigned("session", name))
documented_fields = []
for r in rows("sessions-and-context.md"):
    if len(r) == 3:
        documented_fields += ticked(r[0])
compare("sessions-and-context.md session fields", documented_fields, set(session_fields))

# --- templates and lint --------------------------------------------------------

templates = (DOCS / "templates.md").read_text(encoding="utf-8")
sentence = re.search(r"The registered types are (.*?)\. The", templates).group(1)
compare("templates.md registered types", ticked(sentence),
        ast.literal_eval(assigned("expansion", "REGISTERED_TYPES")))

linting = (DOCS / "linting.md").read_text(encoding="utf-8")
legacy = re.search(r"A legacy file type: (.*?)\.\n", linting).group(1)
compare("linting.md legacy file types", ticked(legacy),
        ast.literal_eval(assigned("lint", "LEGACY_EXTENSIONS")))

pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
script = re.search(r"\[project\.scripts\]\n([\w-]+) = ", pyproject).group(1)
compare("README.md console scripts",
        set(re.findall(r"^(ovos-spec-[\w]+) ", (ROOT / "README.md").read_text(encoding="utf-8"), re.M)),
        [script])

for failure in failures:
    print(failure)
print(f"check_examples: {len(failures)} difference(s)")
sys.exit(1 if failures else 0)
