from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from datetime import datetime, timezone

url = "http://localhost:8086"
token = "your_super_secret_token"     # same as in app.py
org = "plant_chamber"
bucket = "plant_bucket"

client = InfluxDBClient(url=url, token=token, org=org)
write_api = client.write_api(write_options=SYNCHRONOUS)

p = Point("plant_data") \
    .tag("plant", "Test") \
    .field("temperature", 25.1) \
    .time(datetime.now(timezone.utc))

write_api.write(bucket=bucket, record=p)
print("write OK")
