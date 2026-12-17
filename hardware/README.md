# JetKVM ATX extension PCBs (rev 2.3)

Two KiCad 10 boards built from the original `JetKVM_ATX_circuit_diagram.pdf`. Both boards use the same layout for the optocoupler block and the J3 front-panel header, measured from the right-hand edge, and the J5/J2/SW1 column sits at the same distance from that edge. J6 sits at the top of that column on the 328P board and at the bottom on the 32U4 board. The outlines and the MCU side differ.

| | [JetKVM_ATX_328P](JetKVM_ATX_328P) | [JetKVM_ATX_32U4](JetKVM_ATX_32U4) |
|---|---|---|
| Board | 49.8 x 35.5 mm | 57 x 39 mm |
| MCU | ATmega328P-AU (TQFP-32), as in the original circuit | ATmega32U4-AU (TQFP-44) |
| Programming | J2 ISP header only | USB-C (J7) after a one-time bootloader burn via J2 |
| JetKVM UART | `Serial` (PD0/PD1) | `Serial1` (PD2/PD3) |
| Parts | 37 | 46 (adds USB-C, CC/series resistors, UCAP, HWB, D2) |
| Routing | 202 segments, 39 vias | 296 segments, 60 vias |

**Common to both boards**

* **External-MCU interface on J5:** pull the four J5 jumpers and the optocouplers can be driven directly by another controller (for example a Raspberry Pi) through J5's even pins, without the onboard MCU.
* **SMD parts**, the optocouplers included (PC817 gull-wing, e.g. EL817S1). Through-hole: all four pin headers, **J2** (ISP), **J3** (front-panel header), **J5** (MCU link) and **J6** (power), so cables and jumper shunts get a sturdy joint; **J1, the RJ12 jack**, because KiCad's library has no SMD 6P6C footprint; and on the 32U4 board the USB-C shell stakes.
* D1 is a **B5819W Schottky** instead of a 1N4007, for more VCC headroom at 16 MHz (the 32U4 needs at least 4.5 V). On the 32U4 board, D2 ORs in USB power.
* **Board:** 2 layers, 1.6 mm, 4x M3 holes 3.5 mm in from each corner, GND pour on both sides.
* **Rules:** 0.2 mm track and clearance, 0.6/0.3 mm vias, 0.5 mm copper-to-edge (JLCPCB standard).
* **Checks:** ERC 0, DRC 0 violations, 0 unconnected, schematic parity 0 issues, on both boards.
* **Status: not fabricated or tested yet.** The original circuit was untested too (see the top-level README).

| ATmega328P | ATmega32U4 |
|---|---|
| ![328P top](JetKVM_ATX_328P/images/top.png) | ![32U4 top](JetKVM_ATX_32U4/images/top.png) |

## Files (per board directory)

| Path | What |
|---|---|
| `<board>.kicad_pro/.kicad_sch/.kicad_pcb` | KiCad 10 project |
| `<board>_schematic.pdf` | Schematic |
| `fab/<board>_gerbers.zip` | Gerbers and Excellon drill file, ready to upload |
| `fab/*_bom.csv`, `fab/*_cpl.csv` | BOM and pick-and-place (positions in mm) |
| `images/` | 3D renders |

Firmware for both boards: [../firmware](../firmware/README.md) (PlatformIO).

## Connectors

| Ref | Function |
|---|---|
| J1 | RJ12 to the JetKVM. Pin 6 = 5 V in, 3 = KVM TX, 2 = KVM RX (5 V to 3.3 V divider on board), 1 = GND |
| J2 | AVR ISP 2x3, through-hole (pin 2 = +5V, pin 6 = GND) |
| J7 | 32U4 board only: USB-C, used only for flashing and debugging (5.1k CC pull-downs, so any USB-C host powers it) |
| SW1 | Reset |
| J3 | ATX front-panel 1x8, through-hole: to the motherboard's front-panel pins |
| J5 | MCU_LINK 2x4, through-hole: odd pins = MCU side, even pins = optocoupler side; jumpers 1-2, 3-4, 5-6, 7-8 connect them |
| J6 | Power 1x2, through-hole: pin 1 = +5V rail (after D1/D2), pin 2 = GND |

J3 pinout (labelled on the front silkscreen): 1-2 reset switch, 3-4 power switch, 5 HDD LED+, 6 HDD LED-, 7 power LED+, 8 power LED-. The board only taps the motherboard's front-panel pins; it has no pass-through for the case's own buttons and LEDs. To keep those working, connect J3 and the case cables to the motherboard header with a front-panel Y-splitter.

J5 rows (the front silkscreen labels them): 1-2 RST, 3-4 PWR, 5-6 HDD LED, 7-8 power LED. J2 sits directly below J5.

J6 gives an external controller its GND reference. Pin 1 is the board's +5V rail, downstream of the D1 (and on the 32U4, D2) Schottky diodes. You can feed 5 V into it to run the board without the JetKVM, or take a few tens of mA from it. Keep it at or below 5.5 V.

## Operating modes

**Onboard MCU (default):** fit 4 jumper shunts on J5 (1-2, 3-4, 5-6, 7-8). The shunts are not in the BOM; use standard 2.54 mm ones. The MCU drives the optocouplers on these GPIOs:

| Signal | J5 pin (MCU side) | ATmega328P | ATmega32U4 |
|---|---|---|---|
| RST button out | 1 | PC3 (D17/A3) | PC6 (D5) |
| PWR button out | 3 | PC2 (D16/A2) | PB6 (D10) |
| HDD LED in | 5 | PC1 (D15/A1) | PB5 (D9) |
| PWR LED in | 7 | PC0 (D14/A0) | PB4 (D8) |

**External MCU (Raspberry Pi etc.):** remove all 4 J5 shunts, or leave U1 and its parts unpopulated, then wire J5's even pins plus GND:

| Board pin | Signal | Direction | Electrical | Pi example |
|---|---|---|---|---|
| J5-2 | RST | Pi output, active high | opto LED via 220R, about 9 mA at 3.3 V | GPIO27 (pin 13) |
| J5-4 | PWR | Pi output, active high | same as RST | GPIO17 (pin 11) |
| J5-6 | HDD LED | Pi input | open collector, **low = HDD LED on**, needs a pull-up | GPIO23 (pin 16) |
| J5-8 | PWR LED | Pi input | open collector, **low = power LED on**, needs a pull-up | GPIO22 (pin 15) |
| J6-2 (or J2-6) | GND | | | pin 6 (GND) |

> **Never connect a 3.3 V-only MCU to J5 while the J5 jumpers are fitted.** The onboard MCU's pull-ups would put 5 V on the LED lines.

```python
from time import sleep
from gpiozero import DigitalOutputDevice, Button

pwr, rst = DigitalOutputDevice(17), DigitalOutputDevice(27)
pled, hled = Button(22, pull_up=True), Button(23, pull_up=True)  # is_pressed == LED on

pwr.on(); sleep(0.2); pwr.off()   # short power-button press (hold ~5 s to force off)
print("power LED", "on" if pled.is_pressed else "off")
```

## Regenerating

`generator/variants/atmega328p.json` and `generator/variants/atmega32u4.json` are the single source of truth for each board's parts, footprints and nets. Board size and placement per variant are in `gen_pcb.py` (`LAYOUTS`), schematic layout in `gen_sch.py` (`MCU_BLOCKS`).

```sh
generator/build_all.sh               # both boards (or: build_all.sh atmega328p)
generator/export_fab.sh              # Gerbers, drill, BOM, CPL, PDF, renders
```

`build_all.sh` rebuilds the schematic, places the board, routes it with `router.py` (a small built-in 2-layer A* router, one to two minutes per board), pours GND, and exits non-zero unless the netlist matches the spec and ERC, DRC and schematic parity are clean. Re-running it overwrites manual edits made in KiCad. If you would rather hand-polish the routing, edit in KiCad and stop using the scripts.
