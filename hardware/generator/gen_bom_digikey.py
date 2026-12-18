#!/usr/bin/env python3
"""Digi-Key BOM for one board variant (JETKVM_VARIANT), from its spec and parts_digikey.json.

    JETKVM_VARIANT=atmega328p python3 gen_bom_digikey.py out.csv

The columns are named the way Digi-Key's BOM Manager expects them, so the upload
maps them on its own. It matches on Manufacturer Part Number (plus Manufacturer)
and prints Customer Reference on each bag label. Quantities are per board: enter
the number of boards as the build quantity in BOM Manager.
"""
import csv
import json
import os
import re
import sys

from variant import SPEC, MCU_SHORT

HERE = os.path.dirname(os.path.abspath(__file__))
COLUMNS = ['Quantity', 'Manufacturer Part Number', 'Manufacturer', 'Description',
           'Reference Designator', 'Customer Reference', 'Note']
CUSTREF_MAX = 48   # Digi-Key's limit for a customer reference


def refkey(ref):
    m = re.match(r'([A-Z]+)(\d+)$', ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def rows():
    cat = json.load(open(os.path.join(HERE, 'parts_digikey.json')))
    index = {(p['value'], p['footprint']): p for p in cat['parts']}
    groups, missing = {}, []
    for c in SPEC['components']:
        if c['lib_id'].startswith('Mechanical:'):   # mounting holes are not parts
            continue
        p = index.get((c['value'], c['footprint']))
        if p is None:
            missing.append('%s (%s, %s)' % (c['ref'], c['value'], c['footprint']))
            continue
        groups.setdefault(p['mpn'], (p, []))[1].append(c['ref'])
    if missing:
        sys.exit('parts_digikey.json has no Digi-Key part for: ' + ', '.join(missing))
    out = []
    for p, refs in sorted(groups.values(), key=lambda g: min(refkey(r) for r in g[1])):
        des = ','.join(sorted(refs, key=refkey))
        out.append([len(refs), p['mpn'], p['manufacturer'], p['description'], des, des, p.get('note', '')])
    for e in cat['extras']:
        out.append([e['qty'], e['mpn'], e['manufacturer'], e['description'], e['designator'],
                    e['customer_reference'], e.get('note', '')])
    for r in out:   # tag the board, so bags from a mixed order stay apart
        r[5] = ('%s %s' % (MCU_SHORT, r[5]))[:CUSTREF_MAX]
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    data = rows()
    with open(sys.argv[1], 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(data)
    print('%s: %d lines, %d parts per board' % (sys.argv[1], len(data), sum(r[0] for r in data)))


if __name__ == '__main__':
    main()
