#!/usr/bin/env python3
"""Compare a KiCad netlist (kicadsexpr) with the variant spec. Usage: check_netlist.py sch.net"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, find, findall

from variant import SPEC as spec  # noqa: E402
want = {n: set(v) for n, v in spec['nets'].items()}
doc = parse(open(sys.argv[1]).read())[0]
got = {}
for n in findall(find(doc, 'nets'), 'net'):
    name = str(find(n, 'name')[1]).lstrip('/')
    nodes = {'%s.%s' % (find(x, 'ref')[1], find(x, 'pin')[1]) for x in findall(n, 'node')}
    nodes = {x for x in nodes if not x.startswith('#')}
    if name.startswith('unconnected-') or not nodes:
        continue
    got[name] = nodes
bad = 0
for n in sorted(set(want) | set(got)):
    if want.get(n) != got.get(n):
        bad += 1
        print('DIFF %s: missing=%s extra=%s' % (n, sorted(want.get(n, set()) - got.get(n, set())), sorted(got.get(n, set()) - want.get(n, set()))))
print('PASS' if not bad else 'FAIL (%d nets differ)' % bad, '- spec nets %d, netlist nets %d' % (len(want), len(got)))
