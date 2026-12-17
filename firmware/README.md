# Firmware (PlatformIO)

One source file, `src/main.cpp`, builds for both boards in [hardware/](../hardware/README.md). The serial protocol is unchanged (see [Serial Protocol.txt](../Serial%20Protocol.txt)).

| Environment | Board | JetKVM UART | Programmed through |
|---|---|---|---|
| `atmega328p` | `hardware/JetKVM_ATX_328P` | `Serial` (PD0/PD1) | J2 ISP header only (no USB, no bootloader) |
| `atmega32u4` | `hardware/JetKVM_ATX_32U4` | `Serial1` (PD2/PD3) | USB-C (Caterina bootloader) |
| `atmega32u4_isp` | same | same | J2 ISP header: bootloader, fuses, or flashing without a bootloader |

The optocoupler GPIOs differ per chip (boards rev 2.1 and later). `src/main.cpp` picks them by MCU:

| Signal | J5 pin | ATmega328P | ATmega32U4 (Leonardo numbering) |
|---|---|---|---|
| `O_RST_BTN` | 1 | D17 = PC3 (A3) | D5 = PC6 |
| `O_PWR_BTN` | 3 | D16 = PC2 (A2) | D10 = PB6 |
| `I_HDD_LED` | 5 | D15 = PC1 (A1) | D9 = PB5 |
| `I_PWR_LED` | 7 | D14 = PC0 (A0) | D8 = PB4 |

On both chips the four pins are adjacent on the package and face J5, so the traces stay short.

## Build

```sh
cd firmware
pio run                 # builds both boards
```

## Flash the ATmega328P board

The ISP environments default to a **USBasp**. For another programmer, change `upload_protocol` in `platformio.ini`, e.g. `atmelice_isp` or `avrispmkII`. For an Arduino used as ISP: `stk500v1` with `upload_port` and `upload_speed = 19200`, and drop `upload_flags`.

```sh
pio run -e atmega328p -t fuses    # once per new chip: 16 MHz external crystal, BOD 2.7 V
pio run -e atmega328p -t upload
```

## Flash the ATmega32U4 board

New 32U4 chips ship with fuses for an 8 MHz clock (CKDIV8 set) and the Atmel DFU bootloader. So the first time, burn the Leonardo bootloader through J2. That also writes the fuses:

```sh
pio run -e atmega32u4_isp -t bootloader   # once per new chip
pio run -e atmega32u4 -t upload           # every time after that, over USB-C
```

## Arduino IDE

To build without PlatformIO, copy `src/main.cpp` into a sketch folder as `JetKVM_ATX/JetKVM_ATX.ino`. Select **Arduino Uno** (328P board; flash with "Upload Using Programmer") or **Arduino Leonardo** (32U4 board).

Both environments compile. Neither build has been tested on a real board yet.
