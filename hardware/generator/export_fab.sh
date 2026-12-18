#!/bin/sh
# Fabrication outputs for one or more variants (default: all), from the
# boards build_all.sh produced: Gerbers + drill (folder and zip), BOMs (KiCad and Digi-Key),
# pick-and-place, schematic PDF and 3D renders.
#   ./export_fab.sh [atmega32u4] [atmega328p]
set -e
cd "$(dirname "$0")"
VARIANTS=${*:-$(ls variants | sed -n 's/\.json$//p')}
for v in $VARIANTS; do
    PRJ=$(JETKVM_VARIANT=$v python3 -c 'from variant import SPEC; print(SPEC["project"])')
    D=../$PRJ
    echo "=== $v -> $D"
    mkdir -p $D/fab/gerbers $D/images
    rm -f $D/fab/gerbers/* $D/fab/${PRJ}_gerbers.zip
    kicad-cli pcb export gerbers -o $D/fab/gerbers/ \
        --layers F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts $D/$PRJ.kicad_pcb >/dev/null
    kicad-cli pcb export drill --format excellon -o $D/fab/gerbers/ $D/$PRJ.kicad_pcb >/dev/null
    (cd $D/fab/gerbers && zip -q ../${PRJ}_gerbers.zip *)
    kicad-cli pcb export pos --format csv --units mm --side both -o $D/fab/${PRJ}_cpl.csv $D/$PRJ.kicad_pcb >/dev/null
    kicad-cli sch export bom --fields 'Reference,Value,Footprint,${QUANTITY},MPN' --labels Designator,Value,Footprint,Qty,MPN \
        --group-by Value,Footprint --ref-range-delimiter '' -o $D/fab/${PRJ}_bom.csv $D/$PRJ.kicad_sch >/dev/null
    JETKVM_VARIANT=$v python3 gen_bom_digikey.py $D/fab/${PRJ}_bom_digikey.csv
    kicad-cli sch export pdf -o $D/${PRJ}_schematic.pdf $D/$PRJ.kicad_sch >/dev/null
    # high quality casts odd shadows on the bottom view, so the bottom uses basic
    kicad-cli pcb render --side top --width 1600 --height 1000 --quality high -o $D/images/top.png $D/$PRJ.kicad_pcb >/dev/null
    kicad-cli pcb render --side bottom --width 1600 --height 1000 --quality basic -o $D/images/bottom.png $D/$PRJ.kicad_pcb >/dev/null
    ls $D/fab $D/images
done
