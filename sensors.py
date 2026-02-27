import RPi.GPIO as GPIO
import spidev
import board
import adafruit_dht
import time
from datetime import datetime

class SensorReader:
    def __init__(self):
        GPIO.setmode(GPIO.BCM)
        self.dht_device = adafruit_dht.DHT22(board.D4)  # GPIO 4
        self.spi = spidev.SpiDev()
        self.spi.open(0, 0)
        self.spi.max_speed_hz = 1350000
        
        # MCP3008 channels: CH0=soil1, CH1=soil2, CH2=water_level, CH3=LDR
        self.mcp_channels = {'soil1': 1, 'soil2': 2, 'water_level': 3, 'light': 0}
    
    def read_mcp3008(self, channel):
        adc = self.spi.xfer2([1, (8 + channel) << 4, 0])
        data = ((adc[1] & 3) << 8) + adc[2]
        return data / 1024.0 * 100  # Convert to percentage
    
    def read_all(self):
        try:
            temp = self.dht_device.temperature
            humidity = self.dht_device.humidity
        except:
            temp, humidity = 0, 0
        
        soil1 = self.read_mcp3008(self.mcp_channels['soil1'])
        soil2 = self.read_mcp3008(self.mcp_channels['soil2'])
        water_level = self.read_mcp3008(self.mcp_channels['water_level'])
        light = self.read_mcp3008(self.mcp_channels['light'])
        
        return {
            'temp': round(temp, 1),
            'humidity': round(humidity, 1),
            'soil1': round(soil1, 1),
            'soil2': round(soil2, 1),
            'water_level': round(water_level, 1),
            'light': round(light, 1),
            'timestamp': datetime.now().isoformat()
        }
    
    def cleanup(self):
        self.spi.close()
        GPIO.cleanup()
