"""Board variant selection, shared by all generator scripts.

JETKVM_VARIANT=atmega32u4 (default) or atmega328p picks variants/<name>.json,
the single source of truth for that board's parts, footprints and nets.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
VARIANTS = sorted(f[:-5] for f in os.listdir(os.path.join(HERE, 'variants')) if f.endswith('.json'))
NAME = os.environ.get('JETKVM_VARIANT', 'atmega32u4')
if NAME not in VARIANTS:
    raise SystemExit('unknown JETKVM_VARIANT %r (have: %s)' % (NAME, ', '.join(VARIANTS)))
SPEC = json.load(open(os.path.join(HERE, 'variants', NAME + '.json')))
MCU, MCU_SHORT, REV = SPEC['mcu'], SPEC['mcu_short'], SPEC['rev']
