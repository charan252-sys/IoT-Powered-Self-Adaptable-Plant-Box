from gevent import monkey
monkey.patch_all()
import os
import io
from datetime import datetime
from flask import Response, send_file, render_template_string
from flask import Flask, render_template
from flask_socketio import SocketIO, emit
import threading
import time
from sensors import SensorReader
from controls import DeviceController
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

app = Flask(__name__)
app.config['SECRET_KEY'] = 'plant_chamber_secret'
socketio = SocketIO(app, async_mode='gevent', cors_allowed_origins="*")

# Initialize hardware interfaces
sensor_reader = SensorReader()
device_controller = DeviceController()
INFLUX_URL = "http://localhost:8086"      # or "http://<pi-ip>:8086"
INFLUX_TOKEN = "your_super_secret_token"        # paste from UI
INFLUX_ORG = "plant_chamber"              # exact org name
INFLUX_BUCKET = "plant_bucket"            # exact bucket name

client = InfluxDBClient(
    url=INFLUX_URL,
    token=INFLUX_TOKEN,
    org=INFLUX_ORG,
)

write_api = client.write_api(write_options=SYNCHRONOUS)

# --- Picamera2/Image dependencies ---
try:
    from picamera2 import Picamera2
    from PIL import Image
    import numpy as np
    CAMERA_METHOD = "picamera2"
except ImportError:
    CAMERA_METHOD = "simulator"  # Fallback if Picamera2 is not installed

# Camera configuration
CAPTURE_WIDTH = 640
CAPTURE_HEIGHT = 480
CAPTURE_INTERVAL = 5.0          # seconds between snapshots
IMAGE_PATH = "/tmp/picam2_snapshot.jpg"
REFRESH_INTERVAL_MS = 6000      # JS refresh interval

print(f"Active Camera Method: {CAMERA_METHOD}")

camera_stop_event = threading.Event()
# Global states
auto_mode = True
plant_profile = {"name": "Tomato", "soil_min": 30, "soil_max": 70, "temp_max": 30, "humidity_min": 60}

manual_mode = False
manual_values = {
    "temp": None,
    "humidity": None,
    "soil1": None,
    "soil2": None,
    "light": None,
    "water_level": None,
}

@socketio.on('connect')
def handle_connect():
    emit('status', {'auto_mode': auto_mode, 'plant': plant_profile})

@socketio.on('toggle_auto')
def toggle_auto(data):
    global auto_mode
    auto_mode = data['enabled']
    emit('auto_status', {'enabled': auto_mode}, broadcast=True)

@socketio.on('control_device')
def control_device(data):
    device_controller.control(data['device'], data['state'])
    emit('device_status', data, broadcast=True)

@socketio.on("set_manual_values")
def set_manual_values(data):
    global manual_mode, manual_values
    manual_mode = True
    # only overwrite if a field is provided
    for key in manual_values.keys():
        if key in data and data[key] is not None:
            manual_values[key] = float(data[key])
    emit("manual_status", {"manual_mode": manual_mode, "values": manual_values}, broadcast=True)

@socketio.on("exit_manual_mode")
def exit_manual_mode():
    global manual_mode
    manual_mode = False
    emit("manual_status", {"manual_mode": manual_mode}, broadcast=True)

def sensor_loop():
    import time
    while True:
        try:
            data = sensor_reader.read_all()
            if manual_mode:
                for k, v in manual_values.items():
                    if v is not None:
                        data[k] = v
            print("SENSOR:", data, flush=True)
            socketio.emit('sensor_data', data)
            if auto_mode:
                device_controller.auto_control(data, plant_profile)

        except Exception as e:
            print("Sensor error:", repr(e), flush=True)
        time.sleep(5)
# Auto control logic
        if auto_mode:
            device_controller.auto_control(data, plant_profile)
        
        # Write to InfluxDB
        point = Point("plant_data") \
            .tag("plant", plant_profile["name"]) \
            .field("temperature", data['temp']) \
            .field("humidity", data['humidity']) \
            .field("light", data['light']) \
            .field("soil1", data['soil1']) \
            .field("soil2", data['soil2']) \
            .field("water_level", data['water_level'])
        try:
            write_api.write(bucket=INFLUX_BUCKET, record=point)
        except Exception as e:
            print("INFLUX WRITE ERROR:", repr(e), flush=True)

        socketio.emit('sensor_data', data)
        time.sleep(5)
def _picamera2_snapshot_loop():
    """Capture snapshots with Picamera2 and save to IMAGE_PATH."""
    try:
        picam2 = Picamera2()
        config = picam2.create_preview_configuration(
            main={"size": (CAPTURE_WIDTH, CAPTURE_HEIGHT), "format": "RGB888"}
        )
        picam2.configure(config)
        picam2.start()
        print("Picamera2 started successfully for snapshots.")
    except Exception as e:
        print(f"Failed to initialize Picamera2. Falling back to simulator. Error: {e}")
        global CAMERA_METHOD
        CAMERA_METHOD = "simulator"
        return

    while not camera_stop_event.is_set():
        try:
            arr = picam2.capture_array()
            img = Image.fromarray(arr, "RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            data = buf.getvalue()
            with open(IMAGE_PATH, "wb") as f:
                f.write(data)
            print(f"Snapshot saved at {IMAGE_PATH} @ {datetime.now().strftime('%H:%M:%S')}")
        except Exception as e:
            print(f"Picamera2 runtime error during snapshot: {e}")
            time.sleep(1)
        time.sleep(CAPTURE_INTERVAL)

    try:
        picam2.stop()
    except Exception:
        pass


def _simulator_loop():
    """Write a text placeholder file if Picamera2 is not available."""
    while not camera_stop_event.is_set():
        timestamp = datetime.now().strftime("%H:%M:%S")
        sim_message = f"Picamera2 not found. Simulator running.\nLast update: {timestamp}"
        try:
            with open(IMAGE_PATH, "w") as f:
                f.write(sim_message)
            print(sim_message)
        except Exception as e:
            print(f"Simulator failed to write file: {e}")
        time.sleep(CAPTURE_INTERVAL)


def start_camera_thread():
    """Starts the Picamera2 or simulator capture thread."""
    if CAMERA_METHOD == "picamera2":
        target = _picamera2_snapshot_loop
    else:
        target = _simulator_loop

    th = threading.Thread(target=target, daemon=True)
    th.start()
    return th

SNAPSHOT_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Picamera2 Snapshot</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <style>
        .simulator-text {
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100%;
            font-size: 1.5rem;
            color: #ef4444;
            background-color: #fee2e2;
            text-align: center;
            padding: 2rem;
            border: 2px dashed #f87171;
            white-space: pre-wrap;
        }
        #snapshot {
            width: 100%;
            height: auto;
            border-radius: 0.5rem;
            object-fit: contain;
            box-shadow: 0 10px 15px -3px rgba(0,0,0,0.1),
                        0 4px 6px -2px rgba(0,0,0,0.05);
        }
    </style>
</head>
<body class="bg-gray-50 p-4 sm:p-8 font-sans">
    <div class="max-w-3xl mx-auto">
        <header class="text-center mb-8 p-4 bg-white rounded-xl shadow-lg border-b-4 border-amber-500">
<h1 class="text-3xl font-extrabold text-amber-700 sm:text-4xl">
                Raspberry Pi Static Snapshot Viewer 📸
            </h1>
            <p id="method-display" class="mt-2 text-md text-gray-700">
                Capture Method: <span class="font-bold text-amber-600">{{ camera_method.upper() }}</span>
                (Snapshot every {{ capture_interval }} seconds)
            </p>
        </header>

        <div class="bg-white p-6 rounded-xl shadow-xl">
            <h2 class="text-xl font-semibold mb-4 text-gray-800 border-b pb-2">
                Latest Image ({{ IMAGE_PATH }})
            </h2>
            <div class="w-full bg-gray-200 rounded-lg overflow-hidden" style="aspect-ratio: 4/3;">
                <img id="snapshot" src="/camera?timestamp=0"
                     alt="Latest Static Snapshot"
                     class="w-full h-full object-cover rounded-lg">
            </div>
            <div class="mt-6 text-center">
                <button onclick="refreshSnapshot()"
                        class="px-6 py-3 bg-amber-600 text-white font-semibold rounded-lg hover:bg-amber-700">
                    Manually Refresh Snapshot
                </button>
            </div>
        </div>
    </div>

    <script>
        const cameraMethod = "{{ camera_method }}";
        const refreshInterval = {{ REFRESH_INTERVAL_MS }};

        function refreshSnapshot() {
            const img = document.getElementById('snapshot');
            img.src = '/camera?timestamp=' + new Date().getTime();
        }

        window.onload = function() {
            setInterval(refreshSnapshot, refreshInterval);

            if (cameraMethod === 'simulator') {
                const img = document.getElementById('snapshot');
                img.classList.add('simulator-text');
                img.src = '/camera?timestamp=' + new Date().getTime();
            }
        }
    </script>
</body>
</html>
"""
sensor_thread = threading.Thread(target=sensor_loop, daemon=True)
sensor_thread.start()
start_camera_thread()

@app.route("/snapshot")
def snapshot_page():
    """Standalone camera snapshot viewer page."""
    return render_template_string(
        SNAPSHOT_HTML,
        camera_method=CAMERA_METHOD,
        capture_interval=CAPTURE_INTERVAL,
        IMAGE_PATH=IMAGE_PATH,
        REFRESH_INTERVAL_MS=REFRESH_INTERVAL_MS,
    )


@app.route("/camera")
def camera():
    """Serve the latest snapshot from disk."""
    if os.path.exists(IMAGE_PATH):
        if CAMERA_METHOD == "simulator":
            try:
                with open(IMAGE_PATH, "r") as f:
                    return f.read(), 200, {"Content-Type": "text/plain"}
            except Exception:
                return "Simulator error reading text file", 500
        return send_file(IMAGE_PATH, mimetype="image/jpeg")

    return "Snapshot not yet available or capture failed", 404

@app.route('/')
def dashboard():
    return render_template('dashboard.html')

if __name__ == '__main__':
    os.makedirs(os.path.dirname(IMAGE_PATH) or "/tmp", exist_ok=True)
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)
