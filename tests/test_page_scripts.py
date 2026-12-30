"""Each page as the browser gets it: the whole script reads as JavaScript, every button uses names that are there,
and no two script files name the same thing.

The pages are rendered by the app first, because the templates pull each other in ({% include %}). Node then reads
every script of the page without running it, and lists the names each one declares at its top level.

A new page goes in PAGES. A script file under static/ is picked up from the page's own <script src> tags."""
import json
import os
import re
import shutil
import subprocess
from collections import Counter

import pytest

PAGES = ["/", "/orders"]

# Two script files may name the same thing only when it is listed here, as name: reason.
SAME_NAME_ALLOWED = {}

# What a button may use that no script declares: the language and the browser.
BUILT_IN = set("""
    this event window document self globalThis localStorage sessionStorage location history navigator console
    alert confirm prompt fetch setTimeout clearTimeout setInterval clearInterval requestAnimationFrame
    parseInt parseFloat isNaN isFinite Number String Boolean Math JSON Date Object Array Promise Error
    encodeURIComponent decodeURIComponent undefined NaN Infinity
    true false null if else return new typeof instanceof in of void delete var let const function async await
    for while do break continue switch case default try catch finally throw
""".split())

# Run by Node. Reads [{name, text}] and answers {error, names} for each script: error is the syntax error or null,
# names is {name: "function" | "var" | "lexical"} for what the script declares at its top level (lexical: let, const, class).
# The names come from the engine, not from a pattern. A throw is put in front of the script, so the engine sets up the
# script's declarations and stops before the first line of the page's own code: nothing of the page runs.
NODE_READER = r"""
const vm = require('node:vm');
const fs = require('node:fs');
const out = [];
for (const {name, text} of JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))) {
  const names = {};
  let error = null;
  try {
    new vm.Script(text, {filename: name});                                   // parses only
  } catch (e) {
    error = String(e.stack).split('\n').filter(l => !/^\s+at /.test(l)).join('\n').trim();      // where, the line, and what is wrong
  }
  if (!error) {
    const ctx = vm.createContext({});
    const own = () => vm.runInContext('Object.getOwnPropertyNames(globalThis)', ctx);
    const before = new Set(own());
    try {
      vm.runInContext('throw "stop";\n' + text, ctx, {filename: name});
      error = 'the script was not stopped before its first line';
    } catch (e) {
      if (e !== 'stop') error = 'could not list the names: ' + e;
    }
    for (const k of own()) {                                                 // function and var: on the global object
      if (!before.has(k)) names[k] = vm.runInContext('typeof globalThis[' + JSON.stringify(k) + ']', ctx) === 'function' ? 'function' : 'var';
    }
    for (const k of new Set(text.match(/[A-Za-z_$][\w$]*/g) || [])) {        // let, const, class: declared, never given a value
      if (k in names) continue;
      try { vm.runInContext('typeof ' + k, ctx); } catch (e) { if (e.name === 'ReferenceError') names[k] = 'lexical'; }
    }
  }
  out.push({name, error, names});
}
process.stdout.write(JSON.stringify(out));
"""

SCRIPT_TAG = re.compile(r"<script\b([^>]*)>(.*?)</script\b[^>]*>", re.S | re.I)
ON_ATTR = re.compile(r"""(?<![\w$.\-])on[a-z]+\s*=\s*(\\?["'])""")
ON_WINDOW = re.compile(r"\b(?:window|self|globalThis)\.([A-Za-z_$][\w$]*)\s*=(?!=)")
ON_ROOT = re.compile(r"\broot\.([A-Za-z_$][\w$]*)\s*=(?!=)")                                    # in a (function (root, make) {...})(self) wrapper
ON_WINDOW_MANY = re.compile(r"Object\.assign\(\s*window\s*,\s*\{([^{}]*)\}")                      # Object.assign(window, {a, b: c})
NAME = re.compile(r"(?<![\w$.])[A-Za-z_$][\w$]*(?!\s*:(?!:))(?![\w$])")                        # not .member, not {key: ...}
CALL = re.compile(r"(?<![\w$.])[A-Za-z_$][\w$]*(?=\()")
FUNCTION_LINE = re.compile(r"^(?:async\s+)?function\*?\s+([A-Za-z_$][\w$]*)", re.M)
JOINED = re.compile(r"(?<!\\)'.*?(?<!\\)'", re.S)                                               # ' + value + ' between pieces of markup


def find_node():
    node = shutil.which("node")
    if not node and os.environ.get("CI"):
        pytest.fail("node is required in CI: the front-end checks must not be skipped there")
    if not node:
        pytest.skip("node is not installed")
    return node


def scripts_of(html, root, page):
    """[(name, text)] for every script the page loads, in page order. Static files are read from the install."""
    out = []
    for n, m in enumerate(SCRIPT_TAG.finditer(html), 1):
        attrs, body = m.group(1), m.group(2)
        kind = re.search(r"""\btype\s*=\s*["']?([\w/+.\-]+)""", attrs)
        assert not kind or kind.group(1).lower() in ("text/javascript", "application/javascript"), \
            f"{page}: this test only reads plain scripts, and script {n} is type={kind.group(1)}"
        src = re.search(r"""\bsrc\s*=\s*["']([^"']+)""", attrs)
        if not src:
            line = html.count("\n", 0, m.start(2)) + 1
            out.append((f"{page} inline script {n} (line {line} of the page as served)", body))
            continue
        url = src.group(1).split("?")[0]
        assert url.startswith("/static/"), f"{page} loads a script this test can't read: {url}"
        with open(os.path.join(root, *url.strip("/").split("/")), encoding="utf-8") as fh:
            out.append((url, fh.read()))
    return out


def read_with_node(scripts, tmp_path):
    """What Node says about each script, in the same order: {"error": ..., "names": {...}}."""
    node = find_node()
    reader, given = tmp_path / "reader.js", tmp_path / "scripts.json"
    reader.write_text(NODE_READER, encoding="utf-8")
    given.write_text(json.dumps([{"name": n, "text": t} for n, t in scripts]), encoding="utf-8")
    r = subprocess.run([node, str(reader), str(given)], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout)


def _end_of_string(text, i):
    """text[i] opens a string; the index just past its end. A `template` may hold ${...} with more strings inside."""
    quote, i = text[i], i + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == quote:
            return i + 1
        elif quote == "`" and text.startswith("${", i):
            i = _end_of_braces(text, i + 1)
        else:
            i += 1
    return i


def _end_of_braces(text, i):
    """text[i] is {; the index just past the } that closes it."""
    depth = 0
    while i < len(text):
        if text[i] in "'\"`":
            i = _end_of_string(text, i)
            continue
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
        if depth == 0:
            return i
    return i


def handlers_in(text):
    """The value of every on...="..." attribute, in the page's markup and in the markup its scripts build."""
    out = []
    for m in ON_ATTR.finditer(text):
        i = start = m.end()
        while i < len(text) and not text.startswith(m.group(1), i):
            i = _end_of_braces(text, i + 1) if text.startswith("${", i) else i + 1       # a quote inside ${...} doesn't end it
        out.append(text[start:i])
    return out


def names_used(code, pattern=NAME):
    """The names a handler needs to find when it runs. ${...} is worked out when the markup is built, in the builder's
    own scope, so there only the strings are read (they may be handler text), and only for the functions they call."""
    used, rest, i = set(), [], 0
    while i < len(code):                        # first take the ${...} out, also from inside the handler's own strings
        if code.startswith("${", i):
            end = _end_of_braces(code, i + 1)
            inner, j = code[i + 2:end - 1], 0
            while j < len(inner):
                if inner[j] in "'\"`":
                    k = _end_of_string(inner, j)
                    used |= names_used(inner[j + 1:k - 1], CALL)
                    j = k
                else:
                    j += 1
            i = end
        else:
            rest.append(code[i])
            i += 1
    code, rest, i = "".join(rest), [], 0
    if "\\'" in code:                           # markup joined as 'text' + value + 'text': the handler's own quotes are \'
        code = JOINED.sub("", code).replace("\\'", "'")
    while i < len(code):                        # then the strings: what is left is the code
        if code[i] in "'\"`":
            i = _end_of_string(code, i)
            rest.append("''")
        else:
            rest.append(code[i])
            i += 1
    return used | set(pattern.findall("".join(rest)))


class Page:
    """One page as served: its scripts, what Node made of them, and its buttons."""

    def __init__(self, url, html, root, tmp_path):
        self.url, self.html = url, html
        self.scripts = scripts_of(html, root, url)
        self.read = read_with_node(self.scripts, tmp_path)
        self.markup = [html] + [t for n, t in self.scripts if n.startswith("/static/")]

    def errors(self):
        return [f"{s['name']}\n{s['error']}" for s in self.read if s["error"]]

    def globals(self):
        """Every name a button can reach: declared at the top level of a script, or put on window."""
        found = set()
        for (_, text), s in zip(self.scripts, self.read):
            found |= set(s["names"]) | set(ON_WINDOW.findall(text))
            if re.search(r"function\s*\(\s*root\b", text):
                found |= set(ON_ROOT.findall(text))
            for keys in ON_WINDOW_MANY.findall(text):
                found |= {k.split(":")[0].strip() for k in keys.split(",") if k.strip()}
        return found

    def handler_names(self):
        return {n for text in self.markup for code in handlers_in(text) for n in names_used(code)} - BUILT_IN

    def missing(self):
        """{name: a handler that uses it} for names no script of the page provides."""
        have, out = self.globals() | BUILT_IN, {}
        for text in self.markup:
            for code in handlers_in(text):
                for name in names_used(code) - have:
                    out.setdefault(name, code)
        return out

    def declared_twice(self):
        """["name: where and where"] for names declared at the top level more than once. Two plain `var`s are harmless;
        a `let` or `const` after any other stops its whole file, and of two functions the later one silently wins."""
        where = {}
        for (name, text), s in zip(self.scripts, self.read):
            for k, kind in s["names"].items():
                where.setdefault(k, []).append((name, kind))
            for k, n in Counter(FUNCTION_LINE.findall(text)).items():       # twice in one file: fine until they are moved apart
                if n > 1 and s["names"].get(k) == "function":
                    where[k].append((name, "function"))
        return sorted(f"{k}: " + " and ".join(f"{kind} in {name}" for name, kind in v) for k, v in where.items()
                      if len(v) > 1 and {kind for _, kind in v} != {"var"} and k not in SAME_NAME_ALLOWED)


def served(jm, url, tmp_path):
    r = jm.app.app.test_client().get(url)
    assert r.status_code == 200, f"{url} answered {r.status_code}"
    return Page(url, r.get_data(as_text=True), jm.root, tmp_path)


@pytest.fixture(params=PAGES)
def page(request, jm, tmp_path):
    return served(jm, request.param, tmp_path)


def test_every_script_on_the_page_is_valid_javascript(page):
    assert any("inline" in n for n, _ in page.scripts), f"{page.url} has no script of its own: is this the right page?"
    assert not page.errors(), "\n\n".join(page.errors())


def test_every_button_uses_names_that_exist(page):
    assert not page.errors(), "\n\n".join(page.errors())          # names can't be listed from a script that doesn't parse
    missing = page.missing()
    assert not missing, f"{page.url}: nothing on the page declares " + "; ".join(
        f"{name} (used by on...=\"{code[:80]}\")" for name, code in sorted(missing.items()))


def test_no_name_is_declared_twice_across_the_page_scripts(page):
    assert not page.errors(), "\n\n".join(page.errors())
    twice = page.declared_twice()
    assert not twice, f"{page.url}: declared more than once at the top level:\n" + "\n".join(twice)


def test_the_main_screen_is_read_whole(jm, tmp_path):
    """The checks above must not pass by reading nothing."""
    page = served(jm, "/", tmp_path)
    inline = max((t for n, t in page.scripts if "inline" in n), key=len)
    assert inline.count("\n") > 4000, "the main screen's own script was not found whole"
    assert {"/static/proofs/label-engine.js", "/static/proofs/builder.js", "/static/proofs/many.js"} <= {n for n, _ in page.scripts}
    assert len(page.handler_names()) >= 200, sorted(page.handler_names())
    assert {"openJob", "showView", "toggleTheme", "builderSave", "builderOpenFile", "LabelEditor", "LabelEngine"} <= page.globals()


# ── the checks themselves, on small made-up pages ─────────────────────────────
def made_up(tmp_path, html, **static):
    """A page from text, with its static files written under tmp_path."""
    os.makedirs(tmp_path / "static", exist_ok=True)
    for name, text in static.items():
        (tmp_path / "static" / f"{name}.js").write_text(text, encoding="utf-8")
    return Page("/made-up", html, str(tmp_path), tmp_path)


GOOD = """<button onclick="save(1)">Save</button><input onkeydown="if(event.key==='Enter')find(this.value)">
<script>
let COUNT = 0;
const find = q => q;
function save(n) { const inner = n; function helper() {} return inner; }
</script>
<script src="/static/extra.js"></script>"""
EXTRA = "(function () { function save() {} let COUNT; window.Extra = {save}; })();"


def test_a_good_page_has_no_problems(tmp_path):
    page = made_up(tmp_path, GOOD, extra=EXTRA)
    assert (page.errors(), page.missing(), page.declared_twice()) == ([], {}, [])
    assert page.read[0]["names"] == {"COUNT": "lexical", "find": "lexical", "save": "function"}      # not inner, not helper
    assert page.read[1]["names"] == {}                                   # wrapped in a function: nothing at the top level
    assert page.globals() == {"COUNT", "find", "save", "Extra"}


def test_a_syntax_slip_deep_in_a_script_is_caught(tmp_path):
    page = made_up(tmp_path, GOOD.replace("const inner = n;", "const inner = ;"), extra=EXTRA)
    assert len(page.errors()) == 1 and "SyntaxError" in page.errors()[0] and "const inner = ;" in page.errors()[0]


def test_a_syntax_slip_in_a_static_file_is_caught(tmp_path):
    page = made_up(tmp_path, GOOD, extra=EXTRA.replace("let COUNT;", "let COUNT = ;"))
    assert len(page.errors()) == 1 and page.errors()[0].startswith("/static/extra.js")


def test_a_button_whose_function_is_gone_is_caught(tmp_path):
    page = made_up(tmp_path, GOOD.replace("function save(n)", "function saveIt(n)"), extra=EXTRA)
    assert list(page.missing()) == ["save"]                              # the one inside extra.js is not reachable
    built = made_up(tmp_path, "<script>function draw() { return `<a onclick=\"gone(${1})\">x</a>`; }</script>")
    assert list(built.missing()) == ["gone"]                             # markup built by a script counts too


def test_the_same_name_in_two_files_is_caught(tmp_path):
    for second, kind in (("let COUNT = 1;", "lexical"), ("function save() {}", "function"), ("var find;", "var")):
        twice = made_up(tmp_path, GOOD, extra=second).declared_twice()
        assert len(twice) == 1 and twice[0].endswith(f"and {kind} in /static/extra.js"), twice
    assert made_up(tmp_path, "<script>var a;</script><script>var a;</script>").declared_twice() == []
    same_file = made_up(tmp_path, "<script>\nfunction go() {}\nfunction go() {}\n</script>").declared_twice()
    assert len(same_file) == 1 and same_file[0].startswith("go: function in")


def test_what_counts_as_a_name_a_handler_needs():
    assert names_used("if(event.key==='Enter'){event.preventDefault();readyTick('${w}','${l.key}',this.value)}") - BUILT_IN == {"readyTick"}
    assert names_used("${next.track ? `trackJob(${j.id})` : `setStatus('${next.status}', this)`}") - BUILT_IN == {"trackJob", "setStatus"}
    assert names_used("inlaySave(${i}, {size_key: this.value})") - BUILT_IN == {"inlaySave"}
    assert names_used("TL.page=1;tlLoadList()") == {"TL", "tlLoadList"}
    assert names_used("openFolder(${j.id}, ${esc(JSON.stringify(j.folder_path || ''))})") == {"openFolder"}
    assert names_used("workStatus('${j.resume_to || 'In Progress'}')") == {"workStatus"}
    assert names_used("${use || `closeOv('ov-pic');tlSelect(${+t.newer.id})`}") == {"closeOv", "tlSelect"}
    assert names_used("setTheme(\\'' + t.id + '\\');go(\\'[x=' + t.id + ']\\')") == {"setTheme", "go"}
    assert handlers_in("""<a onclick="go(${a ? "x" : 'y'})" data-on="no" onkeydown='stop()'>""") == ["""go(${a ? "x" : 'y'})""", "stop()"]
