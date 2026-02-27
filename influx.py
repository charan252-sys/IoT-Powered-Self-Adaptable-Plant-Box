from datetime import datetime, timezone

p = Point("plant_data") \
    .tag("plant", "Test") \
    .field("temperature", 25.3) \
    .field("humidity", 60.0) \
    .time(datetime.now(timezone.utc))

write_api.write(bucket=INFLUX_BUCKET, record=p)
print("Wrote one point")
