"""Minimal s-expression reader for KiCad 8 library files."""

import re


class Sym(list):
    """A parsed list node that remembers whether it came from parentheses."""


class QStr(str):
    """An atom that was quoted in the source and must be quoted again."""


_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+')


def parse(text):
    tokens = _TOKEN_RE.findall(text)
    pos = 0

    def read():
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        if tok == '(':
            node = Sym()
            while tokens[pos] != ')':
                node.append(read())
            pos += 1
            return node
        if tok == ')':
            raise ValueError('unexpected )')
        if tok.startswith('"'):
            return QStr(tok[1:-1].replace('\\"', '"').replace('\\\\', '\\'))
        return tok

    value = read()
    if pos != len(tokens):
        raise ValueError('trailing tokens')
    return value


def head(node):
    return node[0] if isinstance(node, list) and node else None


def children(node, name):
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == name]


def child(node, name):
    found = children(node, name)
    return found[0] if found else None


def find_symbol(lib_text, name):
    root = parse(lib_text)
    for node in children(root, 'symbol'):
        if node[1] == name:
            return node
    raise KeyError(name)


def symbol_pins(symbol):
    """Return [{number, name, x, y, angle, length, type}] in symbol coords (y up)."""
    pins = []
    for unit in children(symbol, 'symbol'):
        for pin in children(unit, 'pin'):
            at = child(pin, 'at')
            length = child(pin, 'length')
            pname = child(pin, 'name')
            pnum = child(pin, 'number')
            pins.append({
                'number': pnum[1],
                'name': pname[1],
                'type': pin[1],
                'x': float(at[1]),
                'y': float(at[2]),
                'angle': float(at[3]) if len(at) > 3 else 0.0,
                'length': float(length[1]) if length else 0.0,
            })
    return pins


def dump(node, indent=0):
    """Serialize a parsed node back to KiCad s-expression text."""
    pad = '\t' * indent
    if not isinstance(node, list):
        if isinstance(node, QStr):
            return '"' + str(node).replace('\\', '\\\\').replace('"', '\\"') + '"'
        return str(node)
    if not node:
        return '()'
    if all(not isinstance(c, list) for c in node):
        return pad + '(' + ' '.join(dump(c) for c in node) + ')'
    # Leading atoms stay on the opening line, one nested node per line.
    atoms = []
    i = 1
    while i < len(node) and not isinstance(node[i], list):
        atoms.append(dump(node[i]))
        i += 1
    head = '(' + dump(node[0]) + ('' if not atoms else ' ' + ' '.join(atoms))
    lines = [pad + head]
    for c in node[i:]:
        lines.append(dump(c, indent + 1))
    lines.append(pad + ')')
    return '\n'.join(lines)


def dedupe_pins(pins):
    seen = {}
    for pin in pins:
        seen.setdefault(pin['number'], pin)
    return list(seen.values())
