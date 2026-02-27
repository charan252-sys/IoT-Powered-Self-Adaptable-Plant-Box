import RPi.GPIO as GPIO
import time

class DeviceController:
    def __init__(self):
        GPIO.setmode(GPIO.BCM)
        # Relay GPIO pins
        self.pins = {
            'light': 17, 'fan': 18, 'pump1': 27, 'pump2': 22, 
            'humidifier': 23
        }
        for pin in self.pins.values():
            GPIO.setup(pin, GPIO.OUT)
            GPIO.output(pin, GPIO.HIGH)  # Relays off (active low)
    
    def control(self, device, state):
        pin = self.pins.get(device)
        if pin:
            GPIO.output(pin, GPIO.LOW if state else GPIO.HIGH)
    
    def auto_control(self, sensors, profile):
        # Light control
        if sensors['light'] < 30:
            self.control('light', True)
        elif sensors['light'] > 80:
            self.control('light', False)
        
        # Temperature fan
        if sensors['temp'] > profile['temp_max']:
            self.control('fan', True)
        elif sensors['temp'] < profile['temp_max'] - 2:
            self.control('fan', False)
        
        # Soil moisture pumps
        if sensors['soil1'] < profile['soil_min']:
            self.control('pump1', True)
            time.sleep(2)
            self.control('pump1', False)

        if sensors['soil2'] < profile['soil_min']:
            self.control('pump2', True)
            time.sleep(2)
            self.control('pump2', False)
        
        # Humidity
        if sensors['humidity'] < profile['humidity_min']:
            self.control('humidifier', True)
        elif sensors['humidity'] > profile['humidity_min'] + 10:
            self.control('humidifier', False)
    
    def cleanup(self):
        GPIO.cleanup()
