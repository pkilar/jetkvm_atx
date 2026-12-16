"""Minimal KiCad S-expression reader/writer (no dependencies)."""
import math


class Q(str):
    """A quoted string token. Content is stored already escaped (as in the file)."""


def qs(text):
    """Make a quoted token from plain text."""
    return Q(str(text).replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n'))


def tokenize(s):
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in ' \t\r\n':
            i += 1
        elif c in '()':
            yield c
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while s[j] != '"':
                if s[j] == '\\':
                    buf.append(s[j:j + 2])
                    j += 2
                else:
                    buf.append(s[j])
                    j += 1
            yield Q(''.join(buf))
            i = j + 1
        else:
            j = i
            while j < n and s[j] not in ' \t\r\n()"':
                j += 1
            yield s[i:j]
            i = j


def parse(s):
    stack = [[]]
    for t in tokenize(s):
        if t == '(':
            stack.append([])
        elif t == ')':
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(t)
    return stack[0]


def ser(x, ind=0):
    if isinstance(x, list):
        i = 0
        head = []
        while i < len(x) and not isinstance(x[i], list):
            head.append(ser(x[i]))
            i += 1
        if i == len(x):
            return '(' + ' '.join(head) + ')'
        s = '(' + ' '.join(head)
        for e in x[i:]:
            s += '\n' + '\t' * (ind + 1) + ser(e, ind + 1)
        return s + '\n' + '\t' * ind + ')'
    if isinstance(x, Q):
        return '"' + x + '"'
    if isinstance(x, float):
        return num(x)
    return str(x)


def num(v):
    v = round(float(v), 4)
    if v == 0:
        return '0'
    s = ('%.4f' % v).rstrip('0').rstrip('.')
    return s


def find(lst, key):
    for e in lst:
        if isinstance(e, list) and e and e[0] == key:
            return e
    return None


def findall(lst, key):
    return [e for e in lst if isinstance(e, list) and e and e[0] == key]
