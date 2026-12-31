"""Guard: nothing outside lcats/experimental/ may depend on it.

STYLE.md section 2 holds the rule. Decision 4 of PROP-EXPERIMENTAL-CODE-BOUNDARY
defines the forms this guard flags.

The guard reads code; it does not run it. It follows a string to where it is
used, through names assigned in the same file. This is approximate:

- It misses indirect links: a string passed into or returned from a function,
  or an argparse default. The rule still applies to those.
- It can report a string that is only recorded, when the object holding it is
  used as a whole. Keep such a string apart from the paths the code uses.
"""

import ast
import collections
import pathlib
import re
import textwrap
import unittest
import warnings

from parameterized import parameterized

_PACKAGE_ROOT = pathlib.Path(__file__).resolve().parents[2]
_REPO_ROOT = _PACKAGE_ROOT.parent
_SCRIPTS = _PACKAGE_ROOT / "scripts"
_SCANNED = (
    _PACKAGE_ROOT / "src",
    _PACKAGE_ROOT / "tests",
    _PACKAGE_ROOT / "tools",
    _SCRIPTS,
    _REPO_ROOT / "experiments",
)

# Files that already depended on experimental code when the rule was written.
# This list may only shrink: never add a file. An entry covers the whole file.
# WS-EXPERIMENTAL-CODE-BOUNDARY items 4 to 6 remove these links.
_ALLOWLIST = frozenset(
    {
        "experiments/03_cross_segment_relation_pilot/"
        "regression_test_fuzzy_matcher_against_real_segments.py",
        "experiments/08_visualize_dogfood/generators/make_worldcon_sf_overlap.py",
        "lcats/tests/analysis_tests/model_comparison_harness_test.py",
        "lcats/tests/analysis_tests/science_fiction/experiment_runner_test.py",
        "lcats/tests/analysis_tests/science_fiction/rendering_test.py",
        "lcats/tests/analysis_tests/science_fiction/worldcon_spike_test.py",
        "lcats/tests/analysis_tests/text_segmenter_test.py",
    }
)

# The experimental test runner and its implementation module, which must read
# each project's test declaration. This exception is permanent, and it does not
# allow them to import experimental code. Adding a file needs a change to
# STYLE.md or the proposal, not only to this list.
_RUNNER_FILES = frozenset()

_IMPORT = "import"
_SYS_PATH = "sys.path change"
_PATH = "path"
_RUN = "command"
_UNPARSED = "cannot be parsed"
_RUNNER_FORMS = frozenset({_PATH, _RUN})

_PATH_TEXT = re.compile(r"(?:^|[/\\])experimental(?:[/\\]|$)")
_MODULE_TEXT = re.compile(r"^experimental(?:\.|$)")
# A whole command, where the word may stand alone, as in "cd experimental".
_COMMAND_TEXT = re.compile(
    r"(?:(?<![\w.-])|(?<=:-))experimental(?![\w.-])"
    r"|(?<![\w./\\-])experimental\.[A-Za-z_]"
)
# One argument in a list, where the word alone may be prose in a message.
_ARGUMENT_TEXT = re.compile(
    r"(?:^|[/\\=:])experimental(?:[/\\:]|$)"
    r"|(?<![\w.-])experimental[/\\]"
    r"|^experimental\."
)
_SHELL_COMMENT = re.compile(r"(?:^|\s)#.*")

# Calls that use an argument as a path, a module name or a command.
_CALLS = {
    "open": (_PATH, _PATH_TEXT),
    "io.open": (_PATH, _PATH_TEXT),
    "os.open": (_PATH, _PATH_TEXT),
    "os.path.join": (_PATH, _PATH_TEXT),
    "os.chdir": (_PATH, _PATH_TEXT),
    "os.listdir": (_PATH, _PATH_TEXT),
    "os.scandir": (_PATH, _PATH_TEXT),
    "os.walk": (_PATH, _PATH_TEXT),
    "glob.glob": (_PATH, _PATH_TEXT),
    "glob.iglob": (_PATH, _PATH_TEXT),
    "pathlib.Path": (_PATH, _PATH_TEXT),
    "pathlib.PurePath": (_PATH, _PATH_TEXT),
    "pathlib.PosixPath": (_PATH, _PATH_TEXT),
    "pathlib.PurePosixPath": (_PATH, _PATH_TEXT),
    "importlib.util.spec_from_file_location": (_PATH, _PATH_TEXT),
    "runpy.run_path": (_PATH, _PATH_TEXT),
    "runpy.run_module": (_IMPORT, _MODULE_TEXT),
    "importlib.import_module": (_IMPORT, _MODULE_TEXT),
    "importlib.util.find_spec": (_IMPORT, _MODULE_TEXT),
    "__import__": (_IMPORT, _MODULE_TEXT),
    "unittest.mock.patch": (_IMPORT, _MODULE_TEXT),
    "os.system": (_RUN, _COMMAND_TEXT),
    "os.popen": (_RUN, _COMMAND_TEXT),
    "sys.path.insert": (_SYS_PATH, _PATH_TEXT),
    "sys.path.append": (_SYS_PATH, _PATH_TEXT),
    "sys.path.extend": (_SYS_PATH, _PATH_TEXT),
    "site.addsitedir": (_SYS_PATH, _PATH_TEXT),
}
# Path methods, whatever object they are called on.
_PATH_METHODS = frozenset({"joinpath", "glob", "rglob"})

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_SCOPES = _FUNCTIONS + (ast.ClassDef, ast.Module)

# Methods that put an argument into the list or set they are called on.
_ADD_METHODS = frozenset({"add", "append", "extend", "insert"})

Link = collections.namedtuple("Link", ("line", "form"))
# A string on its way through the code. `label` is the dict key or keyword it was
# stored under, if any. `in_list` says whether it was one element of a list.
_Text = collections.namedtuple("_Text", ("value", "label", "in_list"))


class _Module:
    """Finds the experimental links in one parsed Python file."""

    def __init__(self, tree):
        self._nodes = list(ast.walk(tree))
        self._parents = {
            child: node for node in self._nodes for child in ast.iter_child_nodes(node)
        }
        self._imported = {}
        self._bound = collections.defaultdict(set)
        self._outer = collections.defaultdict(set)
        self._classes = {n.name for n in self._nodes if isinstance(n, ast.ClassDef)}
        self._links = set()
        # Name or attribute -> the strings that reach it.
        self._carried = collections.defaultdict(set)
        for node in self._nodes:
            self._record_names(node)

    def links(self):
        for node in self._nodes:
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module]
            else:
                continue
            if any(_MODULE_TEXT.search(name) for name in names):
                self._links.add(Link(node.lineno, _IMPORT))
        # Repeat until no name gains a string, so chains of names are followed.
        before = None
        while before != self._size():
            before = self._size()
            for node in self._nodes:
                for text in self._texts(node):
                    self._follow(node, text)
        return sorted(self._links)

    def _size(self):
        return sum(len(texts) for texts in self._carried.values())

    def _record_names(self, node):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    self._imported[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom) and not node.level:
            for alias in node.names:
                self._imported[alias.asname or alias.name] = (
                    f"{node.module}.{alias.name}"
                )
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            self._bound[self._scope(node)].add(node.id)
        elif isinstance(node, ast.arg):
            self._bound[self._scope(node)].add(node.arg)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            self._outer[self._scope(node)].update(node.names)

    def _scope(self, node):
        while not isinstance(node, _SCOPES):
            child, node = node, self._parents[node]
            if isinstance(node, ast.arguments) and not isinstance(child, ast.arg):
                # A default is evaluated outside the function it belongs to.
                node = self._parents[self._parents[node]]
        return node

    def _key(self, node):
        """Identifies the variable a name or attribute refers to, if known."""
        if isinstance(node, ast.arg):
            return self._scope(node), node.arg
        if isinstance(node, ast.Attribute):
            owner = node.value
            if isinstance(owner, ast.Name) and (
                owner.id in ("self", "cls") or owner.id in self._classes
            ):
                return "attribute", node.attr
            return None
        first = scope = self._scope(node)
        while True:
            visible = scope is first or not isinstance(scope, ast.ClassDef)
            if isinstance(scope, ast.Module) or (
                visible
                and node.id in self._bound[scope]
                and node.id not in self._outer[scope]
            ):
                return scope, node.id
            scope = self._scope(self._parents[scope])

    def _texts(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if "experimental" in node.value:
                return [_Text(node.value, None, False)]
        elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(
            node.ctx, ast.Load
        ):
            return list(self._carried.get(self._key(node), ()))
        return []

    def _carry(self, target, text):
        """Records that a variable, or each variable in a tuple, holds a string."""
        if isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                self._carry(element, text)
        elif isinstance(target, ast.Starred):
            self._carry(target.value, text)
        elif isinstance(target, ast.Subscript):
            self._carry(target.value, text._replace(label=self._constant(target.slice)))
        elif isinstance(target, (ast.Name, ast.Attribute, ast.arg)):
            key = self._key(target)
            if key:
                self._carried[key].add(text)
            if isinstance(target, ast.Name) and isinstance(
                self._scope(target), ast.ClassDef
            ):
                self._carried["attribute", target.id].add(text)

    @staticmethod
    def _constant(node):
        return node.value if isinstance(node, ast.Constant) else None

    def _selected(self, node):
        """Returns the key or attribute read from a node's value, if constant."""
        parent = self._parents.get(node)
        if isinstance(parent, ast.Subscript) and node is parent.value:
            return self._constant(parent.slice)
        if isinstance(parent, ast.Attribute):
            call = self._parents.get(parent)
            if parent.attr == "get" and isinstance(call, ast.Call) and call.args:
                return self._constant(call.args[0])
            return parent.attr
        return None

    def _follow(self, node, text):
        """Walks outward from a string to every use of it in its statement."""
        line = node.lineno
        if text.label is not None:
            selected = self._selected(node)
            if selected is not None:
                if selected != text.label:
                    return  # Another entry of the same record.
                text = text._replace(label=None)
        while True:
            child, node = node, self._parents.get(node)
            if node is None or isinstance(node, (ast.Compare, ast.Lambda)):
                return
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                self._use(line, _PATH, _PATH_TEXT, text)
            elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
                text = text._replace(in_list=True)
            elif isinstance(node, ast.keyword):
                if node.arg == "input":
                    return  # Data sent to a command, not part of it.
                text = text._replace(label=node.arg)
            elif isinstance(node, ast.Call) and child is not node.func:
                self._use(line, *self._call(node.func), text)
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr in _ADD_METHODS
                ):
                    self._carry(node.func.value, text._replace(in_list=True))
            elif isinstance(node, ast.Subscript) and child is node.slice:
                return
            elif isinstance(node, ast.Dict):
                if child in node.keys:
                    return
                key = node.keys[node.values.index(child)]
                text = text._replace(label=self._constant(key))
            elif isinstance(node, ast.NamedExpr):
                self._carry(node.target, text)
            elif isinstance(node, ast.arguments):
                self._carry_default(node, child, text)
                return
            elif isinstance(node, ast.comprehension):
                if child is node.iter:
                    self._carry(node.target, text)
                return
            elif isinstance(node, ast.withitem):
                if node.optional_vars is not None:
                    self._carry(node.optional_vars, text)
                return
            elif isinstance(node, ast.stmt):
                self._follow_statement(node, child, line, text)
                return

    def _follow_statement(self, node, child, line, text):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
            if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
                self._use(line, _PATH, _PATH_TEXT, text)
        elif isinstance(node, (ast.For, ast.AsyncFor)) and child is node.iter:
            targets = [node.target]
        else:
            return
        for target in targets:
            base = target.value if isinstance(target, ast.Subscript) else target
            if self._dotted(base) == "sys.path":
                self._use(line, _SYS_PATH, _PATH_TEXT, text)
            self._carry(target, text)

    def _carry_default(self, arguments, default, text):
        positional = arguments.posonlyargs + arguments.args
        if default in arguments.defaults:
            offset = len(positional) - len(arguments.defaults)
            self._carry(positional[offset + arguments.defaults.index(default)], text)
        elif default in arguments.kw_defaults:
            index = arguments.kw_defaults.index(default)
            self._carry(arguments.kwonlyargs[index], text)

    def _use(self, line, form, pattern, text):
        if pattern is _COMMAND_TEXT and text.in_list:
            pattern = _ARGUMENT_TEXT
        if form and pattern.search(text.value):
            self._links.add(Link(line, form))

    def _call(self, func):
        """Returns the form and text pattern that a called function implies."""
        if isinstance(func, ast.Attribute) and func.attr in _PATH_METHODS:
            return _PATH, _PATH_TEXT
        name = self._dotted(func)
        # A module may be reached through another one, as in runner.pathlib.Path.
        while name:
            if name.startswith(("subprocess.", "asyncio.create_subprocess_")):
                return _RUN, _COMMAND_TEXT
            if name in _CALLS:
                return _CALLS[name]
            name = name.partition(".")[2]
            if "." not in name:
                break  # A method called open is not the built-in open.
        return None, None

    def _dotted(self, node):
        """Returns a function's full dotted name, with import aliases resolved."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return ""
        parts.append(self._imported.get(node.id, node.id))
        return ".".join(reversed(parts))


def _python_links(source):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as error:
        return [Link(getattr(error, "lineno", None) or 1, _UNPARSED)]
    return _Module(tree).links()


def _shell_links(source):
    return [
        Link(number, _RUN)
        for number, line in enumerate(source.splitlines(), start=1)
        if _COMMAND_TEXT.search(_SHELL_COMMENT.sub("", line))
    ]


def _file_links(path):
    source = path.read_bytes()
    first_line = source.split(b"\n", 1)[0]
    if path.suffix == ".py" or (
        first_line.startswith(b"#!") and b"python" in first_line
    ):
        return _python_links(source)
    return _shell_links(source.decode("utf-8"))


def _files(root):
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if any(part.startswith(".") or part == "__pycache__" for part in parts):
            continue
        is_command = path.parent == _SCRIPTS and path.suffix in ("", ".sh")
        if path.is_file() and (path.suffix == ".py" or is_command):
            yield path


def _problems(links_by_file, allowlist, runner_files):
    """Returns one message for each new link and each stale allowlist entry."""
    problems = []
    for name, links in sorted(links_by_file.items()):
        for link in links:
            allowed = (name in allowlist and link.form != _UNPARSED) or (
                name in runner_files and link.form in _RUNNER_FORMS
            )
            if not allowed:
                problems.append(f"{name}:{link.line}: {link.form}")
    for name in sorted(allowlist):
        if not links_by_file.get(name):
            problems.append(f"{name}: no longer needs its entry; remove it")
    return problems


class ExperimentalBoundaryTest(unittest.TestCase):
    """Checks the repository itself."""

    def test_nothing_new_depends_on_experimental_code(self):
        links_by_file = {}
        for root in _SCANNED:
            files = list(_files(root))
            self.assertTrue(files, f"found no files to check in {root}")
            for path in files:
                name = path.relative_to(_REPO_ROOT).as_posix()
                links_by_file[name] = _file_links(path)

        problems = _problems(links_by_file, _ALLOWLIST, _RUNNER_FILES)

        self.assertFalse(
            problems,
            "Code outside lcats/experimental/ must not import, run or read "
            "anything in it. See lcats/STYLE.md, section 2, 'Experimental code "
            "boundary'.\n" + "\n".join(problems),
        )


class PythonLinksTest(unittest.TestCase):
    """Checks which Python code counts as a link."""

    @parameterized.expand(
        [
            ("import", "import experimental.trial", _IMPORT),
            ("import_alias", "import experimental as e", _IMPORT),
            ("import_from", "from experimental import trial", _IMPORT),
            ("import_from_nested", "from experimental.trial import run", _IMPORT),
            (
                "import_module",
                "import importlib\nimportlib.import_module('experimental.trial')",
                _IMPORT,
            ),
            (
                "import_module_f_string",
                "import importlib\nimportlib.import_module(f'experimental.{name}')",
                _IMPORT,
            ),
            ("dunder_import", "__import__('experimental.trial')", _IMPORT),
            (
                "run_module",
                "import runpy\nrunpy.run_module('experimental.trial')",
                _IMPORT,
            ),
            (
                "mock_patch",
                "from unittest import mock\nmock.patch('experimental.trial.run')",
                _IMPORT,
            ),
            (
                "sys_path_insert",
                "import sys\nsys.path.insert(0, 'experimental/trial')",
                _SYS_PATH,
            ),
            (
                "sys_path_through_name",
                "import sys\nroot = 'lcats/experimental'\nsys.path.append(str(root))",
                _SYS_PATH,
            ),
            ("sys_path_add", "import sys\nsys.path += ['experimental']", _SYS_PATH),
            (
                "sys_path_slice",
                "import sys\nsys.path[:0] = ['experimental']",
                _SYS_PATH,
            ),
            (
                "path",
                "import pathlib\npathlib.Path('experimental/trial/a.json')",
                _PATH,
            ),
            (
                "path_no_trailing_slash",
                "from pathlib import Path as P\nP('lcats/experimental')",
                _PATH,
            ),
            (
                "path_through_other_module",
                "from lcats import run\nrun.pathlib.Path('experimental/a.json')",
                _PATH,
            ),
            ("path_join", "import os.path\nos.path.join(r, 'experimental')", _PATH),
            (
                "path_join_alias",
                "from os import path\npath.join('experimental')",
                _PATH,
            ),
            ("open", "open('experimental/a.json')", _PATH),
            ("open_f_string", "open(f'{root}/experimental/{name}.json')", _PATH),
            ("open_added", "open(root + '/experimental/a.json')", _PATH),
            ("joinpath", "root.joinpath('experimental', 'a.json')", _PATH),
            ("slash", "root / 'experimental/trial'", _PATH),
            (
                "slash_several_strings",
                "ROOT = root / 'lcats' / 'experimental' / 'trial' / 'source'",
                _PATH,
            ),
            (
                "spec_from_file_location",
                "from importlib import util\n"
                "util.spec_from_file_location('run', 'experimental/run.py')",
                _PATH,
            ),
            ("run_path", "import runpy\nrunpy.run_path('experimental/run.py')", _PATH),
            (
                "subprocess_argument",
                "import subprocess\nsubprocess.run(['python', 'experimental/run.py'])",
                _RUN,
            ),
            (
                "subprocess_module",
                "import subprocess as sp\n"
                "sp.check_call(['python', '-m', 'experimental.trial'])",
                _RUN,
            ),
            (
                "subprocess_folder",
                "from subprocess import run\nrun(['ls'], cwd='lcats/experimental')",
                _RUN,
            ),
            (
                "os_system",
                "import os\nos.system('cd experimental && python run.py')",
                _RUN,
            ),
            (
                "subprocess_through_other_module",
                "import r\nr.subprocess.run(['python', 'experimental/run.py'])",
                _RUN,
            ),
            (
                "subprocess_option",
                "import subprocess\nsubprocess.run(['x', '--root=experimental'])",
                _RUN,
            ),
            (
                "subprocess_appended",
                "import subprocess\nc = ['python']\nc.append('experimental/run.py')\n"
                "subprocess.run(c)",
                _RUN,
            ),
            ("slash_in_place", "root /= 'experimental'", _PATH),
            (
                "global_name",
                "def f():\n  global X\n  X = 'experimental/a'\ndef g():\n  open(X)",
                _PATH,
            ),
            (
                "nonlocal_name",
                "def f():\n  x = ''\n  def g():\n    nonlocal x\n"
                "    x = 'experimental/a'\n  open(x)",
                _PATH,
            ),
            (
                "default_from_same_name",
                "P = 'experimental/a'\ndef f(P=P):\n  open(P)",
                _PATH,
            ),
            ("dict_item_set", "d['a'] = 'experimental/a'\nopen(d['a'])", _PATH),
            ("dict_get", "d = {'a': 'experimental/a'}\nopen(d.get('a'))", _PATH),
            ("field", "c = Case(p='experimental/a')\nopen(c.p)", _PATH),
            ("name", "path = 'experimental/a.json'\nopen(path)", _PATH),
            ("name_chain", "a = 'experimental/a'\nb = a\nopen(b)", _PATH),
            ("name_used_first", "def f():\n  open(A)\nA = 'experimental/a'", _PATH),
            ("name_import", "m = 'experimental.a'\n__import__(m)", _IMPORT),
            ("loop", "for p in ['experimental/a']:\n  open(p)", _PATH),
            ("comprehension", "[open(p) for p in ('experimental/a',)]", _PATH),
            ("dict_value", "p = {'a': 'experimental/a'}\nopen(p['a'])", _PATH),
            ("default", "def f(p='experimental/a'):\n  open(p)", _PATH),
            ("keyword_default", "def f(*, p='experimental/a'):\n  open(p)", _PATH),
            (
                "class_attribute",
                "class A:\n  P = 'experimental/a'\n  def f(self):\n    open(self.P)",
                _PATH,
            ),
            (
                "instance_attribute",
                "class A:\n  def f(self):\n    self.p = 'experimental/a'\n"
                "  def g(self):\n    open(self.p)",
                _PATH,
            ),
        ]
    )
    def test_reports_link(self, _name, source, form):
        self.assertIn(form, [link.form for link in _python_links(source)])

    @parameterized.expand(
        [
            ("module_docstring", '"""See lcats/experimental/trial/run.py."""'),
            (
                "class_docstring_from_run_pilot_test",
                """
                class TestMaxTokensForModel(unittest.TestCase):
                    \"\"\"hard maximum is 16384 completion tokens (confirmed by a real API
                    rejection quoted in
                    lcats/experimental/model_comparison/wi_llm_0059/run_frontier_paired.py),
                    below _ERW_MAX_TOKENS's 32768 preference.\"\"\"
                """,
            ),
            ("comment", "x = 1  # lcats/experimental/trial/run.py:51-55"),
            ("prose", "text = 'an experimental Telethink station'\nopen(text)"),
            ("recorded_source", "record = {'source_path': 'experimental/a.json'}"),
            (
                "recorded_source_beside_path",
                "r = {'source': 'experimental/a', 'out': 'x'}\nopen(r['out'], 'w')",
            ),
            (
                "recorded_field_beside_path",
                "c = Case(source='experimental/a', out='x')\nopen(c.out)",
            ),
            (
                "same_attribute_on_another_object",
                "class A:\n  source = 'experimental/a'\nopen(args.source)",
            ),
            (
                "command_message",
                "import subprocess\n"
                "subprocess.run(['git', 'commit', '-m', 'an experimental idea'])",
            ),
            (
                "command_input",
                "import subprocess\nsubprocess.run(['x'], input='experimental/a')",
            ),
            ("unused_name", "SOURCE = 'experimental/a.json'\nprint(SOURCE)"),
            ("comparison", "if path == 'experimental/a.json':\n  pass"),
            ("written_as_text", "path.write_text('from experimental/a.json')"),
            ("other_segment", "open('scripts/test_experimental')"),
            ("other_segment_suffix", "open('experimental_data/a.json')"),
            ("other_module", "import experimental_design"),
            ("relative_import", "from .experimental import run"),
            ("experiments_folder", "open('experiments/03_pilot/a.json')"),
            (
                "same_name_in_another_function",
                "def f():\n  p = 'experimental/a'\n  return p\n"
                "def g():\n  p = 'data/a'\n  open(p)",
            ),
        ]
    )
    def test_ignores_non_link(self, _name, source):
        self.assertEqual([], _python_links(textwrap.dedent(source)))

    def test_reports_line_of_use(self):
        source = "import sys\n\nroot = 'experimental/a'\nsys.path.append(root)\n"

        self.assertEqual([Link(4, _SYS_PATH)], _python_links(source))

    @parameterized.expand(
        [("syntax_error", b"x = 1\ndef (:\n", 2), ("null_byte", b"x = '\0'\n", 1)]
    )
    def test_reports_file_that_cannot_be_parsed(self, _name, source, line):
        self.assertEqual([Link(line, _UNPARSED)], _python_links(source))


class ShellLinksTest(unittest.TestCase):
    """Checks which shell script lines count as a link."""

    @parameterized.expand(
        [
            ("folder", "cd experimental"),
            ("nested", 'python "$ROOT/lcats/experimental/trial/run.py"'),
            ("module", "python -m experimental.trial"),
            ("default_value", 'cd "${FOLDER:-experimental}"'),
        ]
    )
    def test_reports_link(self, _name, line):
        self.assertEqual(
            [Link(2, _RUN)], _shell_links(f"#!/usr/bin/env bash\n{line}\n")
        )

    @parameterized.expand(
        [
            ("comment", "  # see lcats/experimental/README.md"),
            ("trailing_comment", "ls src  # not lcats/experimental/"),
            ("runner_name", "scripts/test_experimental"),
            ("other_folder", "ls experimental-old non-experimental"),
        ]
    )
    def test_ignores_non_link(self, _name, line):
        self.assertEqual([], _shell_links(line))


class ProblemsTest(unittest.TestCase):
    """Checks how links are compared with the two exception lists."""

    def test_reports_link_in_unlisted_file(self):
        links = {"a.py": [Link(3, _PATH)], "b.py": []}

        self.assertEqual(["a.py:3: path"], _problems(links, set(), set()))

    def test_allows_every_link_in_allowlisted_file(self):
        links = {"a.py": [Link(3, _PATH), Link(5, _IMPORT)]}

        self.assertEqual([], _problems(links, {"a.py"}, set()))

    @parameterized.expand([("no_links", {"a.py": []}), ("deleted_file", {})])
    def test_reports_stale_allowlist_entry(self, _name, links):
        self.assertEqual(
            ["a.py: no longer needs its entry; remove it"],
            _problems(links, {"a.py"}, set()),
        )

    def test_allowlist_does_not_hide_file_that_cannot_be_parsed(self):
        links = {"a.py": [Link(1, _UNPARSED)]}

        self.assertEqual(
            ["a.py:1: cannot be parsed"], _problems(links, {"a.py"}, set())
        )

    def test_runner_may_read_but_not_import(self):
        links = {"run": [Link(1, _PATH), Link(2, _RUN), Link(3, _IMPORT)]}

        self.assertEqual(["run:3: import"], _problems(links, set(), {"run"}))


if __name__ == "__main__":
    unittest.main()
