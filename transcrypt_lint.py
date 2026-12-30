#!/usr/bin/env python3
"""
transcrypt_lint.py — static checker for the pyjsdl Transcrypt deltas.

Flags source constructs that match the six documented Transcrypt deltas (the
###-marked changes in the published Serpent Duel ts variant). Run it on APP
sources before a transcrypt build:

    python3 transcrypt_lint.py app.py [more.py ...]

Each fix has two shapes: a code revision (the ###-marked convention) or the
documented Transcrypt pragma/compile switch — pragma paths are noted per rule
(transcrypt_docs .../special_facilities.txt; pragmas at definition site,
global switches disadvised for library code):

  PRAGMA      [H] file imports pygame/pyj2d/pyjsdl and mentions pyjsdl or
              transcrypt, but carries no __pragma__ markers — wrap the
              desktop-import block in # __pragma__ ('skip') / ('noskip') and
              detect the platform by import success, not os.name (imports
              are compile-time-only; runtime-conditional imports forbidden —
              sect. 3.1/3.11).
  DICT_ITER   [H] `for v in <container>:` whose loop var is later subscripted
              — dict-like containers need `.keys()` in Transcrypt, or
              __pragma__ ('iconv') locally (sect. 3.10; the global -i switch
              adds a type check to every loop — disadvised).
  SETATTR     [H] `.__setattr__(name, value)` — Transcrypt JS objects take the
              attribute assigned directly.
  TRUTHINESS  [M] `not <bare container>` in if/elif/while — empty JS arrays
              are truthy, so the test never fires; use len(container) == 0 or
              __pragma__ ('tconv') locally (sect. 3.21). Boolean-ish names
              (flag/active/quit/...) are excluded.
  KWARGS      [M] keyword argument at a call site — kwargs break Transcrypt
              emission unless the DEFINING function compiled under
              __pragma__ ('kwargs') (sect. 3.17; global -k disadvised);
              prefer positional args. def/class lines are excluded.

Gate: rules fire only for js-bound sources — files mentioning pyjsdl or
transcrypt, or files linted with --js. A plain pyj2d/Jython-only file
(jython shebang with no pyjsdl/transcrypt mentions) is skipped.

Heuristic, not a parser: comments are stripped cheaply ('#' inside string
literals is not modeled); review flagged lines as suggestions. TRUTHINESS
findings remaining in an already-ported ts file are usually dead branches
under the image path or dict truthiness Transcrypt handles — check, don't
panic.
"""
import re
import sys

BOOLISH = {"flag", "active", "display", "pause", "detect", "quit", "js",
           "java", "pc", "found", "visible", "enable", "enabled", "debug"}


def strip_comment(line):
    if re.match(r'^\s*#', line):
        return ''
    return re.sub(r'\s+#.*$', '', line)


def lint_file(path, force=False):
    findings = []
    with open(path, encoding='utf-8', errors='ignore') as fh:
        lines = fh.read().splitlines()

    src = '\n'.join(lines)
    src_nc = '\n'.join(strip_comment(l) for l in lines)
    shebang = lines[0] if lines else ''
    has_pragma = '__pragma__' in src
    gate = force or ('pyjsdl' in src_nc) or ('transcrypt' in src_nc.lower())
    pragma_sent = False

    if (not gate) and ('jython' in shebang):
        return findings  # pyj2d-only source: Transcrypt deltas do not apply

    for i, raw in enumerate(lines):
        line = strip_comment(raw)
        if not line.strip():
            continue

        if gate and re.search(r'\.__setattr__\s*\(', line):
            findings.append((i + 1, 'SETATTR', 'H',
                             "__setattr__ on a Transcrypt JS object — assign the attribute directly"))

        if not has_pragma and not pragma_sent and gate and re.search(
                r'^\s*(from|import)\s+(pygame|pyj2d|pyjsdl)\b', line):
            pragma_sent = True
            findings.append((i + 1, 'PRAGMA', 'H',
                             "desktop import without __pragma__ ('skip')/('noskip') markers — "
                             "wrap the import block and detect platform by import success"))

        iter_m = re.match(r'^\s*for\s+(\w+)\s+in\s+([\w.]+)\s*:', line)
        if gate and iter_m and not re.search(r'\.(keys|values|items|sprites)\s*$', iter_m.group(2)):
            var, expr = iter_m.group(1), iter_m.group(2)
            indent = len(raw) - len(raw.lstrip())
            used = False
            j = i + 1
            while j < len(lines):
                body_raw = lines[j]
                body = strip_comment(body_raw)
                if body.strip():
                    b_indent = len(body_raw.rstrip('\n')) - len(body_raw.lstrip())
                    if b_indent <= indent:
                        break
                    if re.search(r'\[\s*' + var + r'\s*[\],]', body):
                        used = True
                        break
                j += 1
            if used:
                findings.append((i + 1, 'DICT_ITER', 'H',
                                 f"`for {var} in {expr}:` with {var} subscripted in the body — "
                                 f"dict-like container needs .keys() or __pragma__ ('iconv') locally"))

        truth_m = re.match(r'^\s*(?:if|elif|while)\s+not\s+([\w.]+)\s*:', line)
        if gate and truth_m:
            name = truth_m.group(1).split('.')[-1]
            if name not in BOOLISH:
                findings.append((i + 1, 'TRUTHINESS', 'M',
                                 f"`not {truth_m.group(1)}` — empty JS containers are truthy; "
                                 f"use len({truth_m.group(1)}) == 0 or __pragma__ ('tconv') locally"))

        stripped = line.strip()
        if (gate
                and re.search(r'\(\s*[^()]*,\s*\w+\s*=\s*[^=]', line)
                and not re.match(r'^(def|class)\s', stripped)
                and 'lambda' not in stripped):
            finding_kw = re.search(r'\w+\s*=\s*[^=)]?(?=[,)])', line)
            hint = finding_kw.group(0).strip() if finding_kw else 'kwarg'
            findings.append((i + 1, 'KWARGS', 'M',
                             f"keyword argument ({hint}) at a call site — kwargs need "
                             f"__pragma__ ('kwargs') at the defining function; prefer positional"))

    return findings


def main(argv):
    files = [p for p in argv[1:] if not p.startswith('-')]
    force = '-js' in argv or '--js' in argv
    if not files:
        print(__doc__)
        return 2
    total_h = 0
    total_m = 0
    for path in files:
        try:
            findings = lint_file(path, force=force)
        except OSError as exc:
            print(f"{path}: cannot read ({exc})")
            continue
        print(f"== {path}")
        for line, rule, tier, msg in findings:
            print(f"  {path}:{line}: {rule} [{tier}] {msg}")
        h = sum(1 for f in findings if f[2] == 'H')
        m = len(findings) - h
        total_h += h
        total_m += m
        print(f"   {len(findings)} finding(s) — {h} high, {m} medium")
    print(f"\nSUMMARY: {total_h} high, {total_m} medium across {len(files)} file(s)")
    return 1 if total_h else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))