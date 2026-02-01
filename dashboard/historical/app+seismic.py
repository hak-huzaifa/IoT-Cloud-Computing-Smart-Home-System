import streamlit as st
import boto3
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
import time
import os
import json
import paho.mqtt.client as mqtt
import ssl
import socket

# ========== AWS CONFIGURATION ==========
# Initialize AWS clients
@st.cache_resource
def init_aws_clients():
    return {
        'dynamodb': boto3.client('dynamodb', region_name='eu-north-1'),
        's3': boto3.client('s3')
    }

# Initialize IoT MQTT Client - FIXED WITH YOUR ENDPOINT
@st.cache_resource
@st.cache_resource
def init_iot_client():
    """Initialize AWS IoT MQTT client for sending commands to ESP32"""
    try:
        # Get current user's home directory
        home_dir = os.path.expanduser("~")
        cert_dir = os.path.join(home_dir, "certs")
        
        # Your certificate files (as shown in your terminal)
        cert_paths = {
            'ca': os.path.join(cert_dir, "AmazonRootCA1.pem"),
            'cert': os.path.join(cert_dir, "Devicecertificate-certificate.pem.crt"),
            'key': os.path.join(cert_dir, "private.pem.key")
        }
        
        # Debug: Show what paths we're checking
        st.sidebar.write("🔍 Checking certificate paths...")
        for cert_type, path in cert_paths.items():
            if os.path.exists(path):
                st.sidebar.success(f"✅ Found {cert_type}: {os.path.basename(path)}")
                # Verify file permissions
                try:
                    with open(path, 'r') as f:
                        content = f.read()
                        if 'BEGIN' in content and 'END' in content:
                            st.sidebar.info(f"✓ {cert_type} format OK")
                        else:
                            st.sidebar.error(f"✗ {cert_type} format invalid")
                except Exception as e:
                    st.sidebar.error(f"✗ Cannot read {cert_type}: {str(e)}")
            else:
                st.sidebar.error(f"❌ Missing {cert_type}: {path}")
                return None
        
        # Check if all certificates exist
        if not all(os.path.exists(p) for p in cert_paths.values()):
            st.sidebar.error("❌ Missing certificates. IoT alerts disabled.")
            return None
        
        # Create MQTT client with explicit error handling
        try:
            # Try to use CallbackAPIVersion.VERSION2 (for newer paho-mqtt)
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, 
                                client_id=f"ec2_dashboard_{int(time.time())}")
        except (AttributeError, ValueError):
            # Fallback to older version
            client = mqtt.Client(client_id=f"ec2_dashboard_{int(time.time())}")
        
        # Configure TLS with certificates
        client.tls_set(
            ca_certs=cert_paths['ca'],
            certfile=cert_paths['cert'],
            keyfile=cert_paths['key'],
            tls_version=ssl.PROTOCOL_TLSv1_2,
            cert_reqs=ssl.CERT_REQUIRED
        )
        
        # Disable hostname verification (helps with some DNS issues)
        client.tls_insecure_set(False)
        
        # Set connection timeout
        client.connect_timeout = 10  # 10 seconds
        
        # YOUR AWS IOT ENDPOINT
        iot_endpoint = "a2cuffc7bbitar-ats.iot.eu-north-1.amazonaws.com"
        
        st.sidebar.info(f"🌐 Attempting to connect to IoT Core...")
        st.sidebar.info(f"Endpoint: {iot_endpoint}")
        
        try:
            # Attempt connection with timeout
            client.connect(iot_endpoint, 8883, 60)
            client.loop_start()
            
            # Test connection with small message
            test_topic = "esp32/test_connection"
            test_payload = json.dumps({"test": "connection", "time": datetime.now().isoformat()})
            result = client.publish(test_topic, test_payload)
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                st.sidebar.success("✅ IoT Alert System Ready")
                st.sidebar.info("Connection established to AWS IoT Core")
                return client
            else:
                st.sidebar.error(f"❌ MQTT publish failed with code: {result.rc}")
                return None
                
        except socket.gaierror as e:
            st.sidebar.error(f"❌ DNS Resolution Error")
            st.sidebar.info("Your EC2 instance cannot resolve the IoT endpoint")
            st.sidebar.info("Try: nslookup a2cuffc7bbitar-ats.iot.eu-north-1.amazonaws.com")
            return None
        except socket.timeout as e:
            st.sidebar.error(f"❌ Connection Timeout")
            st.sidebar.info("Check security groups and network ACLs")
            return None
        except Exception as e:
            st.sidebar.error(f"❌ Connection Error: {str(e)[:200]}")
            return None
            
    except Exception as e:
        st.sidebar.error(f"❌ Initialization Error: {str(e)[:200]}")
        return None

def convert_dynamo_item_to_dict(item):
    """Convert DynamoDB item to Python dictionary"""
    result = {}
    
    for key, value in item.items():
        if 'S' in value:
            result[key] = value['S']
        elif 'N' in value:
            try:
                result[key] = float(value['N'])
            except:
                result[key] = value['N']
        elif 'BOOL' in value:
            result[key] = value['BOOL']
        elif 'M' in value:
            nested_result = {}
            for sub_key, sub_val in value['M'].items():
                if 'S' in sub_val:
                    nested_result[sub_key] = sub_val['S']
                elif 'N' in sub_val:
                    try:
                        nested_result[sub_key] = float(sub_val['N'])
                    except:
                        nested_result[sub_key] = sub_val['N']
                elif 'BOOL' in sub_val:
                    nested_result[sub_key] = sub_val['BOOL']
            result[key] = nested_result
        elif 'NULL' in value:
            result[key] = None
    
    return result

# ========== EARTHQUAKE DETECTION LOGIC ==========
class EarthquakeDetector:
    def __init__(self):
        self.alert_active = False
        self.alert_start_time = None
        self.alert_cooldown = 3
        self.last_alert_time = 0
        self.vibration_threshold = 45.0
        self.accel_threshold = 1.3
        
    def check_earthquake_conditions(self, latest_item):
        """Check earthquake conditions"""
        if not latest_item:
            return False
            
        vibration = extract_sensor_value(latest_item, 'payload.vibration_intensity', 0)
        accel_magnitude = extract_sensor_value(latest_item, 'payload.accel_magnitude', 0)
        movement_status = extract_sensor_value(latest_item, 'payload.movement_status', 'Stationary')
        
        # Check all conditions
        earthquake_detected = (
            vibration > self.vibration_threshold and
            accel_magnitude > self.accel_threshold and
            movement_status == 'Moving'
        )
        
        # Cooldown check
        current_time = time.time()
        if current_time - self.last_alert_time < self.alert_cooldown:
            return False
            
        return earthquake_detected
    
    def trigger_alert(self, severity="medium"):
        """Trigger earthquake alert"""
        current_time = time.time()
        self.alert_active = True
        self.alert_start_time = current_time
        self.last_alert_time = current_time
        
        return {
            "alert": True,
            "severity": severity,
            "timestamp": datetime.now().isoformat()
        }
    
    def clear_alert(self):
        """Clear earthquake alert"""
        self.alert_active = False
        self.alert_start_time = None
        
        return {
            "alert": False,
            "timestamp": datetime.now().isoformat()
        }
    
    def check_alert_expiry(self):
        """Check if alert should expire"""
        if self.alert_active and self.alert_start_time:
            current_time = time.time()
            if current_time - self.alert_start_time > self.alert_cooldown:
                return self.clear_alert()
        return None

# ========== ALERT MANAGEMENT ==========
def send_iot_alert(client, alert_data, alert_type="earthquake"):
    """Send alert to ESP32 via AWS IoT"""
    if not client:
        return False
    
    try:
        topic = f"esp32/{alert_type}_alert"
        
        payload = {
            "command": alert_type,
            "severity": alert_data.get("severity", "medium"),
            "timestamp": alert_data.get("timestamp"),
            "action": "activate_siren",
            "pattern": "alternating_red_blue",
            "duration": 10  # Changed from 30 to 10 seconds
        }
        
        result = client.publish(topic, json.dumps(payload))
        
        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            st.sidebar.success(f"✅ Alert sent to ESP32")
            return True
        else:
            st.sidebar.warning(f"⚠️ MQTT error {result.rc}")
            return False
        
    except Exception as e:
        st.sidebar.error(f"❌ Alert send failed: {str(e)[:100]}")
        return False

def extract_sensor_value(item, key_path, default=0):
    """Safely extract value from item using key path"""
    if not item:
        return default
    
    keys = key_path.split('.')
    value = item
    
    for key in keys:
        if isinstance(value, dict):
            value = value.get(key)
        else:
            return default
    
    if value is None:
        return default
    
    try:
        return float(value)
    except:
        return value

# ========== ORIGINAL DASHBOARD FUNCTIONS ==========
def get_last_10_data_points():
    """Get the LAST 10 data points sorted by sequence number"""
    try:
        response = clients['dynamodb'].scan(
            TableName='esp32_sensor_data',
            FilterExpression='device_id = :device_id',
            ExpressionAttributeValues={
                ':device_id': {'S': 'esp32_all_sensors'}
            }
        )
        
        items = response.get('Items', [])
        
        while 'LastEvaluatedKey' in response:
            response = clients['dynamodb'].scan(
                TableName='esp32_sensor_data',
                FilterExpression='device_id = :device_id',
                ExpressionAttributeValues={
                    ':device_id': {'S': 'esp32_all_sensors'}
                },
                ExclusiveStartKey=response['LastEvaluatedKey']
            )
            items.extend(response.get('Items', []))
        
        if not items:
            return []
        
        processed_items = []
        for item in items:
            try:
                processed_item = convert_dynamo_item_to_dict(item)
                payload = processed_item.get('payload', {})
                sequence_number = payload.get('sequence_number')
                
                if sequence_number is None:
                    continue
                
                processed_item['sequence_number'] = float(sequence_number)
                
                aws_timestamp_ms = processed_item.get('aws_timestamp')
                if aws_timestamp_ms:
                    try:
                        dt = datetime.fromtimestamp(aws_timestamp_ms / 1000.0)
                        processed_item['sort_datetime'] = dt
                    except:
                        processed_item['sort_datetime'] = datetime.now()
                else:
                    processed_item['sort_datetime'] = datetime.now()
                
                processed_items.append(processed_item)
            except:
                continue
        
        if not processed_items:
            return []
        
        processed_items.sort(key=lambda x: x.get('sequence_number', 0))
        last_10_items = processed_items[-10:] if len(processed_items) >= 10 else processed_items
        
        return last_10_items
        
    except Exception as e:
        st.error(f"Error fetching data: {str(e)[:200]}")
        return []

def get_latest_data_point():
    """Get the SINGLE latest data point by sequence number"""
    try:
        response = clients['dynamodb'].scan(
            TableName='esp32_sensor_data',
            FilterExpression='device_id = :device_id',
            ExpressionAttributeValues={
                ':device_id': {'S': 'esp32_all_sensors'}
            }
        )
        
        items = response.get('Items', [])
        
        while 'LastEvaluatedKey' in response:
            response = clients['dynamodb'].scan(
                TableName='esp32_sensor_data',
                FilterExpression='device_id = :device_id',
                ExpressionAttributeValues={
                    ':device_id': {'S': 'esp32_all_sensors'}
                },
                ExclusiveStartKey=response['LastEvaluatedKey']
            )
            items.extend(response.get('Items', []))
        
        if not items:
            return None
        
        latest_item = None
        max_sequence = -1
        
        for item in items:
            try:
                processed_item = convert_dynamo_item_to_dict(item)
                payload = processed_item.get('payload', {})
                sequence_number = payload.get('sequence_number')
                
                if sequence_number is None:
                    continue
                
                seq_num = float(sequence_number)
                if seq_num > max_sequence:
                    max_sequence = seq_num
                    latest_item = processed_item
            except:
                continue
        
        if latest_item:
            latest_item['sequence_number'] = max_sequence
            
            aws_timestamp_ms = latest_item.get('aws_timestamp')
            if aws_timestamp_ms:
                try:
                    dt = datetime.fromtimestamp(aws_timestamp_ms / 1000.0)
                    latest_item['sort_datetime'] = dt
                except:
                    latest_item['sort_datetime'] = datetime.now()
            else:
                latest_item['sort_datetime'] = datetime.now()
        
        return latest_item
        
    except Exception as e:
        return None

def create_moving_chart_data_fixed(data_buffer):
    """Create chart data using sequence numbers as x-axis"""
    x_labels = []
    temperatures = []
    humidities = []
    timestamps_display = []
    
    for i, item in enumerate(data_buffer):
        sequence_number = item.get('sequence_number', i + 1)
        
        aws_timestamp_ms = item.get('aws_timestamp')
        if aws_timestamp_ms:
            try:
                dt = datetime.fromtimestamp(aws_timestamp_ms / 1000.0)
                millis = int(aws_timestamp_ms % 1000)
                time_str = f"{dt.strftime('%H:%M:%S')}.{millis:03d}"
                timestamps_display.append(time_str)
            except:
                timestamps_display.append(f"Seq {int(sequence_number)}")
        else:
            timestamps_display.append(f"Seq {int(sequence_number)}")
        
        x_labels.append(f"#{int(sequence_number)}")
        
        temp = extract_sensor_value(item, 'payload.temperature_c', 0)
        hum = extract_sensor_value(item, 'payload.humidity_percent', 0)
        
        temperatures.append(temp)
        humidities.append(hum)
    
    return x_labels, timestamps_display, temperatures, humidities

def create_moving_line_chart_fixed(x_labels, timestamps_display, temperatures, humidities):
    """Create chart with sequence numbers on x-axis"""
    if not x_labels or len(x_labels) <= 1:
        return None
    
    fig = make_subplots(
        rows=2, cols=1,
        subplot_titles=('Temperature (°C)', 'Humidity (%)'),
        vertical_spacing=0.15,
        shared_xaxes=True
    )
    
    fig.add_trace(
        go.Scatter(
            x=x_labels,
            y=temperatures,
            mode='lines+markers',
            name='Temperature',
            line=dict(color='red', width=2),
            marker=dict(size=8, color='red'),
            hovertemplate='Sequence: %{x}<br>Time: %{customdata}<br>Temp: %{y:.2f}°C<extra></extra>',
            customdata=timestamps_display
        ),
        row=1, col=1
    )
    
    fig.add_trace(
        go.Scatter(
            x=x_labels,
            y=humidities,
            mode='lines+markers',
            name='Humidity',
            line=dict(color='blue', width=2),
            marker=dict(size=8, color='blue'),
            hovertemplate='Sequence: %{x}<br>Time: %{customdata}<br>Humidity: %{y:.2f}%<extra></extra>',
            customdata=timestamps_display
        ),
        row=2, col=1
    )
    
    fig.update_xaxes(
        title_text="Sequence Number",
        tickmode='array',
        tickvals=x_labels,
        tickangle=0,
        row=2, col=1
    )
    
    fig.update_yaxes(title_text="°C", row=1, col=1)
    fig.update_yaxes(title_text="%", row=2, col=1)
    
    fig.update_layout(
        height=500,
        showlegend=True,
        title_text=f"Real-time Sensor Data (Last {len(x_labels)} readings)",
        title_x=0.5,
        hovermode='closest',
        margin=dict(t=80, b=80)
    )
    
    return fig

def create_sensor_status_table(latest_item):
    """Create table showing the latest data point"""
    if not latest_item:
        return pd.DataFrame()
    
    table_data = []
    
    def format_value(val):
        if val is None:
            return 'N/A'
        if isinstance(val, (int, float)):
            if isinstance(val, float):
                return f"{val:.2f}"
            return str(val)
        return str(val)
    
    payload = latest_item.get('payload', {})
    
    aws_datetime = latest_item.get('aws_datetime', 'N/A')
    table_data.append({'Sensor': 'AWS DateTime', 'Value': aws_datetime})
    
    table_data.append({'Sensor': 'Device ID', 'Value': format_value(latest_item.get('device_id', payload.get('device_id', 'N/A')))})
    table_data.append({'Sensor': 'Sequence Number', 'Value': format_value(latest_item.get('sequence_number', payload.get('sequence_number', 'N/A')))})
    
    device_timestamp = latest_item.get('timestamp') or payload.get('timestamp')
    aws_timestamp_ms = latest_item.get('aws_timestamp')
    
    if device_timestamp and aws_timestamp_ms:
        try:
            if device_timestamp < 10000000000:
                device_timestamp_ms = device_timestamp * 1000
            else:
                device_timestamp_ms = device_timestamp
            
            processing_time_ms = aws_timestamp_ms - device_timestamp_ms
            processing_time_sec = processing_time_ms / 1000
            
            if processing_time_sec >= 0:
                table_data.append({'Sensor': 'Processing Time', 'Value': f"{processing_time_sec:.3f} seconds"})
        except:
            pass
    
    table_data.append({'Sensor': 'Temperature (°C)', 'Value': format_value(extract_sensor_value(latest_item, 'payload.temperature_c'))})
    table_data.append({'Sensor': 'Humidity (%)', 'Value': format_value(extract_sensor_value(latest_item, 'payload.humidity_percent'))})
    table_data.append({'Sensor': 'Light Intensity (lux)', 'Value': format_value(extract_sensor_value(latest_item, 'payload.light_intensity_lux'))})
    table_data.append({'Sensor': 'Movement Status', 'Value': format_value(extract_sensor_value(latest_item, 'payload.movement_status'))})
    table_data.append({'Sensor': 'Orientation', 'Value': format_value(extract_sensor_value(latest_item, 'payload.orientation'))})
    table_data.append({'Sensor': 'Object Status', 'Value': format_value(extract_sensor_value(latest_item, 'payload.object_status'))})
    table_data.append({'Sensor': 'Light Status', 'Value': format_value(extract_sensor_value(latest_item, 'payload.light_status'))})
    table_data.append({'Sensor': 'Comfort Level', 'Value': format_value(extract_sensor_value(latest_item, 'payload.comfort_level'))})
    table_data.append({'Sensor': 'WiFi RSSI', 'Value': format_value(extract_sensor_value(latest_item, 'payload.rssi'))})
    table_data.append({'Sensor': 'Pressure (hPa)', 'Value': format_value(extract_sensor_value(latest_item, 'payload.pressure_hpa'))})
    
    df = pd.DataFrame(table_data)
    return df

def create_detailed_sensor_card(latest_item):
    """Create a detailed card for the latest sensor values"""
    if not latest_item:
        return
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        temp = extract_sensor_value(latest_item, 'payload.temperature_c', 0)
        hum = extract_sensor_value(latest_item, 'payload.humidity_percent', 0)
        
        st.metric("Temperature", f"{temp:.1f}°C")
        st.metric("Humidity", f"{hum:.1f}%")
    
    with col2:
        light = extract_sensor_value(latest_item, 'payload.light_intensity_lux', 0)
        pressure = extract_sensor_value(latest_item, 'payload.pressure_hpa', 0)
        
        st.metric("Light Intensity", f"{light:.0f} lux")
        st.metric("Pressure", f"{pressure:.1f} hPa")
    
    with col3:
        rssi = extract_sensor_value(latest_item, 'payload.rssi', 0)
        seq = latest_item.get('sequence_number', 0)
        
        st.metric("WiFi RSSI", f"{rssi} dBm")
        st.metric("Sequence #", f"{int(seq)}")

def create_status_indicators(latest_item):
    """Create visual status indicators"""
    if not latest_item:
        return
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        movement = extract_sensor_value(latest_item, 'payload.movement_status', 'Unknown')
        st.metric("Movement Status", movement)
    
    with col2:
        orientation = extract_sensor_value(latest_item, 'payload.orientation', 'Unknown')
        st.metric("Orientation", orientation)
    
    with col3:
        object_status = extract_sensor_value(latest_item, 'payload.object_status', 'Unknown')
        st.metric("Object Detection", object_status)
    
    with col4:
        light_status = extract_sensor_value(latest_item, 'payload.light_status', 'Unknown')
        st.metric("Light Status", light_status)

def create_earthquake_panel(detector, latest_item, iot_client):
    """Create earthquake detection panel"""
    st.subheader("🌍 Seismic Activity Monitor")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        vibration = extract_sensor_value(latest_item, 'payload.vibration_intensity', 0)
        st.metric("Vibration", f"{vibration:.1f}", 
                 delta="HIGH" if vibration > detector.vibration_threshold else "Normal")
    
    with col2:
        accel = extract_sensor_value(latest_item, 'payload.accel_magnitude', 0)
        st.metric("Acceleration", f"{accel:.2f}g",
                 delta="HIGH" if accel > detector.accel_threshold else "Normal")
    
    with col3:
        movement = extract_sensor_value(latest_item, 'payload.movement_status', 'Stationary')
        status_color = "🔴" if movement == 'Moving' else "🟢"
        st.metric("Movement", f"{status_color} {movement}")
    
    if detector.alert_active:
        st.error("🚨 **SEISMIC ACTIVITY DETECTED!** Alert sent to ESP32")
        
        if detector.alert_start_time:
            elapsed = time.time() - detector.alert_start_time
            remaining = max(0, detector.alert_cooldown - elapsed)
            st.progress(1 - (remaining / detector.alert_cooldown), 
                       text=f"Alert active - {int(remaining)}s remaining")
    else:
        st.success("✅ System Normal")

# ========== MAIN APPLICATION ==========
def main():
    st.set_page_config(
        page_title="ESP32 Sensor Dashboard",
        page_icon="📊",
        layout="wide"
    )
    
    st.title("ESP32 Real-time Sensor Dashboard")
    st.markdown("**Real-time monitoring with earthquake detection**")
    st.markdown("---")
    
    # Initialize AWS clients
    global clients
    clients = init_aws_clients()
    
    # Initialize IoT Client
    iot_client = init_iot_client()
    
    # Initialize session state
    if 'data_buffer' not in st.session_state:
        st.session_state.data_buffer = []
    if 'last_update' not in st.session_state:
        st.session_state.last_update = 0
    if 'update_count' not in st.session_state:
        st.session_state.update_count = 0
    if 'initialized' not in st.session_state:
        st.session_state.initialized = False
    if 'last_sequence' not in st.session_state:
        st.session_state.last_sequence = -1
    if 'earthquake_detector' not in st.session_state:
        st.session_state.earthquake_detector = EarthquakeDetector()
    
    # Sidebar configuration
    with st.sidebar:
        st.header("Dashboard Configuration")
        
        update_interval = st.slider(
            "Update Interval (seconds)",
            min_value=5,
            max_value=30,
            value=10
        )
        
        st.markdown("---")
        
        st.subheader("🌋 Earthquake Detection")
        enable_detection = st.checkbox("Enable Earthquake Detection", value=True)
        
        if enable_detection:
            vibration_thresh = st.slider(
                "Vibration Threshold",
                min_value=10.0,
                max_value=100.0,
                value=45.0,
                step=1.0
            )
            
            accel_thresh = st.slider(
                "Acceleration Threshold (g)",
                min_value=0.5,
                max_value=3.0,
                value=1.3,
                step=0.1
            )
            
            detector = st.session_state.earthquake_detector
            detector.vibration_threshold = vibration_thresh
            detector.accel_threshold = accel_thresh
            
            if st.button("🟢 Clear Alert Manually", use_container_width=True):
                clear_data = detector.clear_alert()
                if iot_client:
                    send_iot_alert(iot_client, clear_data, "clear_alert")
                st.rerun()
        
        st.markdown("---")
        
        if st.button("🔄 Manual Refresh", use_container_width=True):
            st.session_state.last_update = 0
            st.rerun()
        
        historical_clicked = st.button("📈 Historical Data Analysis", use_container_width=True)
        
        st.markdown("---")
        
        st.info(f"Dashboard Updates: {st.session_state.update_count}")
        
        current_time = time.time()
        time_since_update = current_time - st.session_state.last_update
        next_update = max(0, update_interval - time_since_update)
        st.info(f"Next update in: {next_update:.0f}s")
        
        st.markdown("---")
        st.caption(f"Data points in buffer: {len(st.session_state.data_buffer)}/10")
    
    if historical_clicked:
        ec2_ip = os.environ.get('EC2_PUBLIC_IP', '52.65.110.18')
        js = f"window.open('http://{ec2_ip}:8502', '_blank');"
        st.components.v1.html(f"<script>{js}</script>")
    
    # INITIAL LOAD
    if not st.session_state.initialized:
        with st.spinner("Loading initial data from DynamoDB..."):
            initial_data = get_last_10_data_points()
            
            if initial_data:
                st.session_state.data_buffer = initial_data
                st.session_state.initialized = True
                st.session_state.last_update = time.time()
                st.session_state.update_count = 1
                
                if initial_data:
                    latest_item = initial_data[-1]
                    latest_sequence = latest_item.get('sequence_number', -1)
                    st.session_state.last_sequence = latest_sequence
                
                st.success(f"✅ Loaded {len(initial_data)} data points")
            else:
                st.error("❌ Could not load initial data")
                return
    
    # REGULAR UPDATES
    current_time = time.time()
    if current_time - st.session_state.last_update > update_interval:
        with st.spinner("Fetching latest sensor data..."):
            new_data = get_latest_data_point()
            
            if new_data:
                new_sequence = new_data.get('sequence_number', -1)
                
                if new_sequence > st.session_state.last_sequence:
                    if len(st.session_state.data_buffer) >= 10:
                        st.session_state.data_buffer.pop(0)
                    
                    st.session_state.data_buffer.append(new_data)
                    st.session_state.last_sequence = new_sequence
                    
                    st.session_state.last_update = current_time
                    st.session_state.update_count += 1
                    
                    detector = st.session_state.earthquake_detector
                    
                    expiry_data = detector.check_alert_expiry()
                    if expiry_data and iot_client:
                        send_iot_alert(iot_client, expiry_data, "clear_alert")
                    
                    if enable_detection and detector.check_earthquake_conditions(new_data):
                        alert_data = detector.trigger_alert("medium")
                        
                        if iot_client:
                            success = send_iot_alert(iot_client, alert_data)
                            if success:
                                st.sidebar.success(f"🚨 Alert sent to ESP32!")
                            else:
                                st.sidebar.error("❌ Failed to send alert")
                        
                        st.sidebar.warning(f"⚠️ Seismic activity detected at Seq #{int(new_sequence)}")
                    
                    st.sidebar.success(f"✅ Data updated. Seq #{int(new_sequence)}")
                else:
                    st.sidebar.info(f"⏳ No new data. Latest sequence: {int(st.session_state.last_sequence)}")
                    st.session_state.last_update = current_time
            else:
                st.sidebar.warning("⚠️ No data from DynamoDB")
                st.session_state.last_update = current_time
    
    latest_item = st.session_state.data_buffer[-1] if st.session_state.data_buffer else None
    
    if st.session_state.data_buffer:
        if enable_detection:
            create_earthquake_panel(
                st.session_state.earthquake_detector, 
                latest_item, 
                iot_client
            )
            st.markdown("---")
        
        st.subheader("Current Sensor Readings")
        create_detailed_sensor_card(latest_item)
        
        st.subheader("Sensor Status Indicators")
        create_status_indicators(latest_item)
        
        st.subheader("Temperature & Humidity Trends")
        
        x_labels, timestamps_display, temperatures, humidities = create_moving_chart_data_fixed(st.session_state.data_buffer)
        
        fig = create_moving_line_chart_fixed(x_labels, timestamps_display, temperatures, humidities)
        if fig:
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.warning("No data available for chart")
        
        st.subheader("Latest Sensor Readings Table")
        status_df = create_sensor_status_table(latest_item)
        
        if not status_df.empty:
            st.table(status_df)
        else:
            st.info("No detailed sensor data available")
        
        with st.expander("🔍 Debug Information"):
            col1, col2 = st.columns(2)
            
            with col1:
                st.write(f"Buffer size: {len(st.session_state.data_buffer)}/10")
                st.write(f"Total updates: {st.session_state.update_count}")
                st.write(f"Last update: {datetime.fromtimestamp(st.session_state.last_update).strftime('%H:%M:%S')}")
                st.write(f"Latest sequence: {int(st.session_state.last_sequence)}")
            
            with col2:
                time_since_update = current_time - st.session_state.last_update
                next_update = max(0, update_interval - time_since_update)
                st.write(f"Next update in: {next_update:.1f}s")
                
                buffer_info = []
                for i, item in enumerate(st.session_state.data_buffer):
                    seq = item.get('sequence_number', i+1)
                    aws_time = item.get('aws_datetime', 'N/A')
                    if aws_time != 'N/A' and ' ' in aws_time:
                        time_display = aws_time.split(' ')[1]
                    else:
                        time_display = aws_time
                    
                    buffer_info.append({
                        'Pos': i+1,
                        'Sequence': f"#{int(seq)}",
                        'Time': time_display,
                        'Temp (°C)': f"{extract_sensor_value(item, 'payload.temperature_c', 0):.1f}",
                        'Hum (%)': f"{extract_sensor_value(item, 'payload.humidity_percent', 0):.1f}"
                    })
                
                if buffer_info:
                    st.table(pd.DataFrame(buffer_info))
    else:
        st.error("No data available")
    
    time.sleep(1)
    st.rerun()

if __name__ == "__main__":
    main()