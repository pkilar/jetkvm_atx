#!/bin/sh
# Regenerate schematic + PCB for one or more board variants and verify them.
#   ./build_all.sh                 # every variant in variants/
#   ./build_all.sh atmega328p      # just one
# Exits non-zero unless the netlist matches the spec and ERC, DRC and
# schematic parity are all clean.
set -e
cd "$(dirname "$0")"
VARIANTS=${*:-$(ls variants | sed -n 's/\.json$//p')}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
for v in $VARIANTS; do
    export JETKVM_VARIANT=$v
    PRJ=$(python3 -c 'from variant import SPEC; print(SPEC["project"])')
    P=../$PRJ/$PRJ
    echo "=== $v -> $PRJ"
    python3 gen_sch.py
    kicad-cli sch export netlist --format kicadsexpr -o "$TMP/$v.net" $P.kicad_sch >/dev/null
    python3 check_netlist.py "$TMP/$v.net"
    kicad-cli sch erc --severity-all --exit-code-violations -o "$TMP/$v-erc.rpt" $P.kicad_sch
    python3 gen_pcb.py build      # placement, outline, silkscreen, net classes
    python3 router.py             # 2-layer A* router (~1-2 min)
    python3 gen_pcb.py finish     # GND pours on both layers
    kicad-cli pcb drc --severity-all --schematic-parity --exit-code-violations -o "$TMP/$v-drc.rpt" $P.kicad_pcb
    echo "=== $v: ERC + DRC clean"
done
