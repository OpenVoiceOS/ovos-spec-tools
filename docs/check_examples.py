"""Compare the docs with the source text. Exit 1 on a difference.

It compares the tables and the stated defaults with the source. On each page
it also compares the imports, the keyword arguments, the method names, the
topics and the code names. It does not run an example.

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

# --- method and function tables -----------------------------------------------

def definitions(module, owner=None):
    """The functions of a module, or the methods of one of its classes."""
    body = MODULES[module].body
    if owner:
        body = next(n for n in body if isinstance(n, ast.ClassDef) and n.name == owner).body
    return {f.name: f for f in body if isinstance(f, ast.FunctionDef)}


def parameters(module, function):
    """``(name, default as written or None)`` for each parameter of a function."""
    args = function.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    pairs = list(zip(positional, defaults)) + list(zip(args.kwonlyargs, args.kw_defaults))
    return [(a.arg, None if d is None else literal_default(module, d))
            for a, d in pairs if a.arg not in ("self", "cls")]


def documented_calls(page, header, section=None):
    """The first cell of each row of the tables whose header starts with ``header``.

    With ``section``, only the text under the heading of that name is read.
    """
    cells, inside = [], False
    text = (DOCS / page).read_text(encoding="utf-8")
    if section:
        text = re.split(r"^##+ ", text.split(f"# {section}\n", 1)[1], flags=re.M)[0]
    for line in text.splitlines():
        if line.startswith(f"| {header} |"):
            inside = True
        elif not line.startswith("|"):
            inside = False
        elif inside and line.startswith("| `"):
            cells.append(line.split("|")[1].strip().strip("`"))
    return cells


def check_calls(page, header, module, owner=None, expected=None, rename=None, section=None):
    """Each documented call names a function and its leading parameters.

    A documented default equals the source default. A parameter that the page
    leaves out has a default. With ``expected``, the table lists those names.
    """
    functions = definitions(module, owner)
    calls = documented_calls(page, header, section)
    names = []
    for cell in calls:
        node = ast.parse(cell, mode="eval").body
        name = node.func.id
        names.append(name)
        if name not in functions:
            failures.append(f"{page} {cell}: no such function in {module}.py")
            continue
        documented = [(a.id, None) for a in node.args]
        documented += [(k.arg, ast.unparse(k.value)) for k in node.keywords]
        source = parameters(module, functions[name])
        documented = [((rename or {}).get(n, n), d) for n, d in documented]
        same = len(documented) <= len(source) and all(
            n == sn and (d is None or d == sd)
            for (n, d), (sn, sd) in zip(documented, source))
        if not same or any(sd is None for _, sd in source[len(documented):]):
            failures.append(f"{page} {cell}: the source parameters are {source}")
    if expected is None:
        print(f"{page} {header} table: {len(names)} calls compared")
    else:
        compare(f"{page} {header} table", names, expected)


def public(module, owner=None):
    return [n for n in definitions(module, owner) if not n.startswith("_")]


check_calls("locale-resources.md", "Method", "resources", "LocaleResources",
            public("resources", "LocaleResources"), {"name": "base_name"})
check_calls("locale-resources.md", "Function", "resources", rename={"line": "template_line"})
check_calls("sessions-and-context.md", "Method", "session", "Session",
            [n for n in public("session", "Session") if "handler" in n or "response" in n],
            section="Handler lists")
check_calls("sessions-and-context.md", "Function", "context", expected=public("context"))
check_calls("sessions-and-context.md", "Method", "session", "SessionManager",
            section="SessionManager")

# --- defaults and limits ------------------------------------------------------


def value_of(module, name):
    return ast.literal_eval(assigned(module, name))


def stated(page, pattern, expected):
    """The text that ``pattern`` captures on the page equals the source value."""
    found = re.search(pattern, (DOCS / page).read_text(encoding="utf-8"))
    got = found.group(1).replace(",", "") if found else None
    print(f"{page} stated value: {got}")
    if got != str(expected):
        failures.append(f"{page}: page states {got!r} for {pattern!r}, source gives {expected!r}")


stated("sessions-and-context.md", r"with a limit of (\d+)", value_of("session", "DEFAULT_CONVERSE_HANDLERS_CAP"))
cache = definitions("intent")["_static_locale_resources"].decorator_list[0]
stated("intents.md", r"keeps the (\d+) directories", ast.literal_eval(cache.keywords[0].value))

compare("intents.md typed-slot table", [plain(r[0]) for r in rows("intents.md")],
        value_of("expansion", "REGISTERED_TYPES"))
kinds = next(r[1] for r in rows("intents.md") if plain(r[0]) == "location")
compare("intents.md location kinds", [t for t in ticked(kinds) if t.isalpha() and t not in ("kind", "null")],
        value_of("intent", "_LOCATION_KINDS"))

init = definitions("messages", "NamespaceTranslator")["__init__"]
compare("bus-namespaces.md translator arguments",
        [f"{plain(r[0])}={plain(r[1])}" for r in bus if len(r) == 3 and r[0].strip("`") in
         [n for n, _ in parameters("messages", init)]],
        [f"{n}={d}" for n, d in parameters("messages", init)])

file_roles = {plain(r[0]): r[1] for r in rows("locale-resources.md") if r[0].startswith("`.")}
compare("locale-resources.md file roles", [f"{k} {v}" for k, v in file_roles.items()],
        [f"{e} yes" for e in value_of("resources", "SLOT_BEARING_ROLES")]
        + [f"{e} no" for e in value_of("resources", "SLOT_FREE_ROLES")]
        + [f"{value_of('resources', 'PROMPT_ROLE')} yes"])

# --- lint options and version ladder ------------------------------------------

options = {}
for node in ast.walk(definitions("lint")["main"]):
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument":
        flag = node.args[0].value
        if flag.startswith("--"):
            choices = next((k.value for k in node.keywords if k.arg == "choices"), None)
            options[flag] = flag if choices is None else \
                f"{flag} {{{','.join(map(str, ast.literal_eval(choices)))}}}"
lint_rows = rows("linting.md")
compare("linting.md options", [plain(r[0]) for r in lint_rows if plain(r[0]).startswith("--")],
        options.values())
default_version = value_of("lint", "DEFAULT_SPEC_VERSION")
stated("linting.md", r"the target version, default (\d+)", default_version)
stated("linting.md", r"\| (\d+) \| [^|]*\(default\)", default_version)
stated("linting.md", r"lint_locale\(path, spec_version=(\d+)\)", default_version)
ladder = {int(r[0]): r[1] for r in lint_rows if r[0].isdigit()}
roles = {".blacklist": "_BLACKLIST_SINCE", ".prompt": "_PROMPT_ROLE_SINCE",
         ".required": "_REQUIRED_ROLE_SINCE", "<name>": "_VOCABULARY_REFERENCE_SINCE"}
compare("linting.md version ladder",
        [f"{version} {token}" for version, cell in ladder.items() for token in ticked(cell)],
        [f"{value_of('lint', constant)} {token}" for token, constant in roles.items()])
stated("linting.md", r"reference with a version below (\d+)", value_of("lint", "_VOCABULARY_REFERENCE_SINCE"))

# --- the names on every page --------------------------------------------------

#: names that a page states as absent from the library, and the class that does not have them
ABSENT = {"extras": ("session", "Session"), "handle_sync": ("session", "SessionManager"),
          "SESSION_SYNC": ("messages", "SpecMessage")}
#: names on a page that belong to Python, to another package or to a specification
FOREIGN = {"random.Random", "FileNotFoundError", "LookupError", "ValueError", "AssertionError",
           "OSError", "NaN", "FakeBus", "requires_context", "excludes_context"}
EXAMPLE_TOPICS = {"ovos.ping", "ovos.pong", "ovos.context.set", "ovos.intent.list.response"}

known, attributes = set(), set()
for tree in MODULES.values():
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            known.add(node.name)
            attributes.add(node.name)
        elif isinstance(node, ast.arg):
            known.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            known.add(node.id)
            attributes.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            known.add(node.attr)
            attributes.add(node.attr)
        elif isinstance(node, ast.alias):
            known.add(node.asname or node.name)
        elif isinstance(node, ast.keyword) and node.arg:
            known.add(node.arg)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
            known.add(node.value)
known |= set(MODULES) | {PKG.name}
legacy_topics = {k.value for k in migration.keys}
topics = set(members.values()) | legacy_topics | EXAMPLE_TOPICS

for name, (module, owner) in ABSENT.items():
    body = next(n for n in MODULES[module].body if isinstance(n, ast.ClassDef) and n.name == owner)
    has = set(definitions(module, owner))
    has |= {t.id for s in body.body if isinstance(s, ast.Assign) for t in s.targets}
    has |= {n.attr for n in ast.walk(body) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    if name in has:
        failures.append(f"{owner} has {name}, which a page states as absent")


def callables(name):
    """The parameter names that each definition of ``name`` accepts, or None when any keyword goes."""
    accepted, found = set(), False
    for module, tree in MODULES.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == name:
                node = next((f for f in node.body if isinstance(f, ast.FunctionDef)
                             and f.name == "__init__"), None)
            elif not (isinstance(node, ast.FunctionDef) and node.name == name):
                continue
            if node is None or node.args.kwarg:
                return None
            found = True
            accepted |= {n for n, _ in parameters(module, node)}
    return accepted if found else None


pages = [ROOT / "README.md"] + sorted(DOCS.glob("*.md"))
blocks_checked = names_checked = 0
for page in pages:
    text = re.sub(r"<!--.*?-->", "", page.read_text(encoding="utf-8"), flags=re.S)
    local = set()
    for block in re.findall(r"^```python\n(.*?)^```", text, re.M | re.S):
        blocks_checked += 1
        try:
            tree = ast.parse(block)
        except SyntaxError as error:
            failures.append(f"{page.name}: a python block does not parse: {error}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module.startswith("ovos_spec_tools"):
                module = node.module.partition(".")[2]
                for alias in node.names:
                    ok = alias.name in imported if not module else \
                        any(getattr(n, "name", None) == alias.name for n in MODULES[module].body)
                    if not ok:
                        failures.append(f"{page.name}: {node.module} has no {alias.name}")
            elif isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
                name = getattr(node.func, "id", None) or node.func.attr
                if isinstance(node.func, ast.Attribute) and name not in attributes:
                    failures.append(f"{page.name}: no method {name} in the package")
                accepted = callables(name)
                for keyword in node.keywords:
                    if accepted is not None and keyword.arg not in accepted:
                        failures.append(f"{page.name}: {name} has no argument {keyword.arg}")
    prose = re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)
    for token in re.findall(r"`([^`\n]+)`", prose):
        token = token.replace("\\|", "|")
        if token in ABSENT or token in legacy_topics:
            continue
        elif re.fullmatch(r"ovos(\.[a-z0-9_]+)+", token):
            names_checked += 1
            if token not in topics:
                failures.append(f"{page.name}: `{token}` is not a SpecMessage topic")
        elif token not in FOREIGN:
            # a name, a dotted name or a call, with an identifier-like shape
            match = re.fullmatch(r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(\(.*\))?", token)
            if not match:
                continue
            name, call = match.group(1).split(".")[-1], match.group(2)
            code_like = call is not None or "_" in name or re.search(r"[a-z][A-Z]|^[A-Z]{3,}$", name)
            if not code_like:
                continue
            names_checked += 1
            if name not in known:
                failures.append(f"{page.name}: `{token}` is not a name of the source")
print(f"all pages: {len(pages)} pages, {blocks_checked} python blocks, {names_checked} names and topics compared")

for failure in failures:
    print(failure)
print(f"check_examples: {len(failures)} difference(s)")
sys.exit(1 if failures else 0)
