/*
  Third-Party ATX Extension for the JetKVM

  Builds for both boards in hardware/ (see platformio.ini):
    atmega328p  JetKVM_ATX_328P   JetKVM UART = Serial  (PD0 RXD  / PD1 TXD)
    atmega32u4  JetKVM_ATX_32U4   JetKVM UART = Serial1 (PD2 RXD1 / PD3 TXD1);
                                  Serial is the USB port on this chip.

  Optocoupler GPIOs (boards rev 2.1 and later; Arduino pin numbers differ per chip):
               328P (MiniCore)   32U4 (Leonardo)    J5 pin (MCU side)
    O_RST_BTN  D17 = PC3 (A3)    D5  = PC6          1
    O_PWR_BTN  D16 = PC2 (A2)    D10 = PB6          3
    I_HDD_LED  D15 = PC1 (A1)    D9  = PB5          5
    I_PWR_LED  D14 = PC0 (A0)    D8  = PB4          7

  Serial protocol: see "Serial Protocol.txt" in the repository root.
*/
#include <Arduino.h>

#if defined(__AVR_ATmega32U4__)
const int O_RST_BTN = 5;    // PC6
const int O_PWR_BTN = 10;   // PB6
const int I_HDD_LED = 9;    // PB5
const int I_PWR_LED = 8;    // PB4
#elif defined(__AVR_ATmega328P__)
const int O_RST_BTN = 17;   // PC3 / A3
const int O_PWR_BTN = 16;   // PC2 / A2
const int I_HDD_LED = 15;   // PC1 / A1
const int I_PWR_LED = 14;   // PC0 / A0
#else
#error "Unsupported MCU: the JetKVM ATX boards use the ATmega328P or ATmega32U4"
#endif

#ifndef KVM_SERIAL
#if defined(__AVR_ATmega32U4__)
#define KVM_SERIAL Serial1
#else
#define KVM_SERIAL Serial
#endif
#endif

String serial_input = "";

int new_is_hdd_off = 1;
int new_is_pwr_off = 1;
int new_is_rst_pressed = 0;
int new_is_pwr_pressed = 0;

int old_is_hdd_off = 1;
int old_is_pwr_off = 1;
int old_is_rst_pressed = 0;
int old_is_pwr_pressed = 0;

void setup() {
  KVM_SERIAL.begin(115200);
  pinMode(O_RST_BTN, OUTPUT);           //OUTPUT for RST_BTN
  pinMode(O_PWR_BTN, OUTPUT);           //OUTPUT for PWR_BTN
  pinMode(I_PWR_LED, INPUT_PULLUP);     //INPUT for PWR_LED
  pinMode(I_HDD_LED, INPUT_PULLUP);     //INPUT for HDD_LED
}

void loop() {

  //Save serial input
  while(KVM_SERIAL.available()){
    char c = KVM_SERIAL.read();
    serial_input += c;
    delay(5);
  }

  serial_input.replace("\r", "");
  serial_input.replace("\n", "");

  if (serial_input.length() >0){
    //Case 1: Request to push power button
    if (serial_input == "BTN_PWR_ON"){
      digitalWrite(O_PWR_BTN, HIGH);
      new_is_pwr_pressed = 1;
    }

    if (serial_input == "BTN_PWR_OFF"){
      digitalWrite(O_PWR_BTN, LOW);
      new_is_pwr_pressed = 0;
    }

    //Case 2: Request to push reset button
    if (serial_input == "BTN_RST_ON"){
      digitalWrite(O_RST_BTN, HIGH);
      new_is_rst_pressed = 1;
    }

    if (serial_input == "BTN_RST_OFF"){
      digitalWrite(O_RST_BTN, LOW);
      new_is_rst_pressed = 0;
    }
  }

  //Case 3: HDD LED activity
  if (digitalRead(I_HDD_LED) == LOW) {
    new_is_hdd_off = 0;
  } else {
    new_is_hdd_off = 1;
  }

  //Case 4: Power LED activity
  if (digitalRead(I_PWR_LED) == LOW) {
    new_is_pwr_off = 0;
  } else {
    new_is_pwr_off = 1;
  }

  //Send response if anything changed
  if (new_is_hdd_off != old_is_hdd_off || new_is_pwr_off != old_is_pwr_off || new_is_rst_pressed != old_is_rst_pressed || new_is_pwr_pressed != old_is_pwr_pressed){
    KVM_SERIAL.print(new_is_hdd_off);
    KVM_SERIAL.print(new_is_pwr_off);
    KVM_SERIAL.print(new_is_rst_pressed);
    KVM_SERIAL.print(new_is_pwr_pressed);
    KVM_SERIAL.print("\n");

    old_is_hdd_off = new_is_hdd_off;
    old_is_pwr_off = new_is_pwr_off;
    old_is_rst_pressed = new_is_rst_pressed;
    old_is_pwr_pressed = new_is_pwr_pressed;
  }

  //Reset Serial input after each cycle
  serial_input = "";
}
