#!/usr/bin/env python3
"""Skrypt testowy laserowego czujnika jakości powietrza PM2.5 HM3301 na I2C (adres 0x40)."""

import time
import sys

try:
    import smbus2
except ImportError:
    print("Brak biblioteki smbus2. Zainstaluj: pip install smbus2")
    sys.exit(1)

HM3301_I2C_ADDR = 0x40
HM3301_SELECT_REG = 0x88


class HM3301Sensor:
    def __init__(self, bus_num=1, address=HM3301_I2C_ADDR):
        self.bus_num = bus_num
        self.address = address
        self.bus = None

    def init_sensor(self):
        """Inicjalizuje połączenie I2C z czujnikiem."""
        try:
            self.bus = smbus2.SMBus(self.bus_num)
            # Wyślij komendę aktywacji/wyboru rejestru
            self.bus.write_byte(self.address, HM3301_SELECT_REG)
            time.sleep(0.1)
            return True
        except Exception as e:
            print(f"Błąd inicjalizacji czujnika HM3301 na adresie 0x{self.address:02x}: {e}")
            return False

    def read_data(self):
        """Odczytuje dane z czujnika HM3301."""
        if not self.bus:
            if not self.init_sensor():
                return None

        try:
            # Odczyt 29 bajtów danych
            msg = smbus2.i2c_msg.read(self.address, 29)
            self.bus.i2c_rdwr(msg)
            data = list(msg)

            if len(data) < 29:
                return None

            # Obliczanie sumy kontrolnej CRC
            calc_crc = sum(data[:28]) & 0xFF
            crc_ok = (calc_crc == data[28])

            # Parsowanie wartości dla środowiska atmosferycznego (Atmospheric)
            pm1_0_atm = (data[10] << 8) | data[11]
            pm2_5_atm = (data[12] << 8) | data[13]
            pm10_atm  = (data[14] << 8) | data[14+1]

            # Parsowanie wartości standardowych (CF=1)
            pm1_0_std = (data[4] << 8) | data[5]
            pm2_5_std = (data[6] << 8) | data[7]
            pm10_std  = (data[8] << 8) | data[9]

            return {
                "pm1_0": pm1_0_atm,
                "pm2_5": pm2_5_atm,
                "pm10": pm10_atm,
                "pm1_0_std": pm1_0_std,
                "pm2_5_std": pm2_5_std,
                "pm10_std": pm10_std,
                "crc_ok": crc_ok,
                "raw": data
            }

        except Exception as e:
            print(f"Błąd odczytu z HM3301: {e}")
            return None

    def close(self):
        if self.bus:
            try:
                self.bus.close()
            except Exception:
                pass


def get_quality_status(pm2_5):
    """Zwraca słowny opis jakości powietrza na podstawie PM2.5 (normy WHO/PL)."""
    if pm2_5 <= 13:
        return "Bardzo dobra 🟢"
    elif pm2_5 <= 35:
        return "Dobra 🟡"
    elif pm2_5 <= 55:
        return "Umiarkowana 🟠"
    elif pm2_5 <= 75:
        return "Zła 🔴"
    else:
        return "Bardzo zła 🟣 (Zagrożenie!)"


def main():
    print("=" * 60)
    print("  TEST CZUJNIKA LASEROWEGO PYŁU ZAWIESZONEGO HM3301 (PM2.5)")
    print("=" * 60)

    sensor = HM3301Sensor()
    if not sensor.init_sensor():
        print("✗ Nie udało się powiązać z czujnikiem HM3301.")
        sys.exit(1)

    print("✓ Czujnik HM3301 wykryty na magistrali I2C (adres 0x40)!")
    print("Odczytuję próbki jakości powietrza...\n")

    try:
        for i in range(1, 6):
            time.sleep(1)
            res = sensor.read_data()
            if res:
                status = get_quality_status(res["pm2_5"])
                print(f"Próbka #{i}:")
                print(f"  PM 1.0 : {res['pm1_0']:3d} µg/m³")
                print(f"  PM 2.5 : {res['pm2_5']:3d} µg/m³  --> Jakość powietrza: {status}")
                print(f"  PM 10  : {res['pm10']:3d} µg/m³")
                print(f"  Status CRC: {'OK ✓' if res['crc_ok'] else 'Błąd sumy kontrolnej ⚠️'}")
                print("-" * 40)
            else:
                print(f"Próbka #{i}: Błąd odczytu z czujnika")

    except KeyboardInterrupt:
        print("\nPrzerwano przez użytkownika.")
    finally:
        sensor.close()
        print("\nTest zakończony.")


if __name__ == "__main__":
    main()
