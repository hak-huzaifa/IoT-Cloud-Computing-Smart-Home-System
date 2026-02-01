import streamlit as st
import boto3
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
import json
import numpy as np
from io import StringIO
import os

# Initialize S3 client
@st.cache_resource
def init_s3_client():
    return boto3.client('s3')

def get_latest_s3_files(bucket_name, prefix='sensor-data/', limit=1000):
    """Get LATEST N files from S3 bucket sorted by LastModified (newest first)"""
    try:
        s3 = init_s3_client()
        
        # List objects in bucket
        response = s3.list_objects_v2(
            Bucket=bucket_name,
            Prefix=prefix
        )
        
        if 'Contents' not in response:
            st.error("No files found in S3 bucket")
            return []
        
        # Sort files by LastModified date (newest first)
        files = sorted(
            response['Contents'],
            key=lambda x: x['LastModified'],
            reverse=True  # Newest first
        )
        
        # Take only the LATEST N files
        latest_files = files[:limit]
        
        st.info(f"Found {len(files)} total files. Loading {len(latest_files)} latest files.")
        return latest_files
        
    except Exception as e:
        st.error(f"Error accessing S3: {str(e)}")
        return []

def read_s3_file(bucket_name, key):
    """Read and parse a single JSON file from S3"""
    try:
        s3 = init_s3_client()
        
        # Get file content
        response = s3.get_object(Bucket=bucket_name, Key=key)
        content = response['Body'].read().decode('utf-8')
        
        # Parse JSON
        data = json.loads(content)
        
        # Extract timestamp from filename (filename format: timestamp.json)
        filename = key.split('/')[-1]
        timestamp_str = filename.replace('.json', '')
        
        # Try to parse AWS arrival time from filename
        try:
            # Format example: 2024-12-04T12-30-45-123Z
            # Remove dashes and Z for parsing
            timestamp_str_clean = timestamp_str.replace('Z', '')
            parts = timestamp_str_clean.split('T')
            if len(parts) == 2:
                date_part = parts[0]
                time_part = parts[1].replace('-', ':')
                aws_arrival_time = datetime.strptime(f"{date_part} {time_part}", '%Y-%m-%d %H:%M:%S')
            else:
                aws_arrival_time = datetime.now()
        except:
            aws_arrival_time = datetime.now()
        
        return {
            'data': data,
            'aws_arrival_time': aws_arrival_time,
            'filename': filename,
            's3_key': key
        }
        
    except Exception as e:
        st.warning(f"Error reading file {key}: {str(e)[:100]}")
        return None

def extract_metrics_from_data(item):
    """Extract all required metrics from your specific JSON structure"""
    try:
        data = item['data']
        payload = data.get('payload', {})
        
        # Helper function to safely convert to float
        def safe_float(val, default=0.0):
            if val is None:
                return default
            try:
                return float(val)
            except:
                return default
        
        # Helper function to safely convert to string
        def safe_str(val, default="Unknown"):
            if val is None:
                return default
            try:
                return str(val)
            except:
                return default
        
        # Helper function to safely convert to int
        def safe_int(val, default=0):
            if val is None:
                return default
            try:
                return int(float(val))
            except:
                return default
        
        # Extract metrics based on your JSON structure
        metrics = {
            # File info
            'filename': item['filename'],
            's3_key': item['s3_key'],
            'aws_arrival_time': item['aws_arrival_time'],
            
            # Device info
            'device_id': safe_str(data.get('device_id', 'Unknown')),
            
            # Timestamps
            'device_timestamp': safe_float(data.get('timestamp', 0)),
            'payload_timestamp': safe_float(payload.get('timestamp', 0)),
            
            # Temperature and humidity
            'temperature_c': safe_float(payload.get('temperature_c', 0)),
            'humidity_percent': safe_float(payload.get('humidity_percent', 0)),
            'heat_index_c': safe_float(payload.get('heat_index_c', 0)),
            'dew_point_c': safe_float(payload.get('dew_point_c', 0)),
            
            # Light sensors
            'light_intensity_lux': safe_float(payload.get('light_intensity_lux', 0)),
            'ldr_sensor_raw': safe_int(payload.get('ldr_sensor_raw', 0)),
            'brightness_level': safe_str(payload.get('brightness_level', 'Unknown')),
            
            # Motion sensors
            'movement_status': safe_str(payload.get('movement_status', 'Unknown')),
            'orientation': safe_str(payload.get('orientation', 'Unknown')),
            'accel_x_g': safe_float(payload.get('accel_x_g', 0)),
            'accel_y_g': safe_float(payload.get('accel_y_g', 0)),
            'accel_z_g': safe_float(payload.get('accel_z_g', 0)),
            'accel_magnitude': safe_float(payload.get('accel_magnitude', 0)),
            'vibration_intensity': safe_float(payload.get('vibration_intensity', 0)),
            
            # Object detection
            'object_status': safe_str(payload.get('object_status', 'Unknown')),
            'ir_sensor_raw': safe_int(payload.get('ir_sensor_raw', 0)),
            'proximity_index': safe_int(payload.get('proximity_index', 0)),
            
            # Pressure and altitude
            'pressure_hpa': safe_float(payload.get('pressure_hpa', 0)),
            'altitude_m': safe_float(payload.get('altitude_m', 0)),
            
            # WiFi and system info
            'rssi': safe_int(payload.get('rssi', 0)),
            'wifi_ip': safe_str(payload.get('wifi_ip', 'Unknown')),
            'cpu_utilization': safe_int(payload.get('cpu_utilization', 0)),
            'computation_time_micros': safe_int(payload.get('computation_time_micros', 0)),
            'payload_size_bytes': safe_int(payload.get('payload_size_bytes', 0)),
            
            # Status indicators
            'light_status': safe_str(payload.get('light_status', 'Unknown')),
            'comfort_level': safe_str(payload.get('comfort_level', 'Unknown')),
            'temperature_status': safe_str(payload.get('temperature_status', 'Unknown')),
            'humidity_status': safe_str(payload.get('humidity_status', 'Unknown')),
            
            # Sequence number
            'sequence_number': safe_int(payload.get('sequence_number', 0))
        }
        
        return metrics
        
    except Exception as e:
        st.warning(f"Error extracting metrics: {str(e)[:100]}")
        return None

def calculate_statistics(df):
    """Calculate various statistics from DataFrame with consistent data types"""
    stats = {}
    
    # Numeric columns for statistics (float type)
    numeric_cols_float = [
        'temperature_c', 'humidity_percent', 'heat_index_c', 'dew_point_c',
        'light_intensity_lux', 'accel_x_g', 'accel_y_g', 'accel_z_g',
        'accel_magnitude', 'vibration_intensity', 'pressure_hpa', 'altitude_m'
    ]
    
    for col in numeric_cols_float:
        if col in df.columns:
            # Convert to numeric, handle errors
            df[col] = pd.to_numeric(df[col], errors='coerce')
            # Calculate statistics
            stats[f'{col}_avg'] = float(df[col].mean(skipna=True))
            stats[f'{col}_min'] = float(df[col].min(skipna=True))
            stats[f'{col}_max'] = float(df[col].max(skipna=True))
            stats[f'{col}_std'] = float(df[col].std(skipna=True))
    
    # Integer columns for statistics
    numeric_cols_int = [
        'ldr_sensor_raw', 'ir_sensor_raw', 'proximity_index', 'rssi',
        'cpu_utilization', 'computation_time_micros', 'payload_size_bytes',
        'sequence_number'
    ]
    
    for col in numeric_cols_int:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
            stats[f'{col}_avg'] = float(df[col].mean(skipna=True))
            stats[f'{col}_min'] = float(df[col].min(skipna=True))
            stats[f'{col}_max'] = float(df[col].max(skipna=True))
    
    # Categorical columns counts
    categorical_cols = [
        'movement_status', 'orientation', 'object_status', 'light_status',
        'comfort_level', 'brightness_level', 'temperature_status',
        'humidity_status', 'light_status'
    ]
    
    for col in categorical_cols:
        if col in df.columns:
            value_counts = df[col].value_counts()
            stats[f'{col}_counts'] = value_counts.to_dict()
    
    # Overall statistics
    stats['total_records'] = int(len(df))
    
    # Calculate processing time if possible
    if 'aws_arrival_time' in df.columns and 'device_timestamp' in df.columns:
        # Convert device timestamp to datetime (assuming it's in seconds)
        try:
            # Handle device timestamp (could be in seconds or milliseconds)
            def convert_timestamp(ts):
                try:
                    # If timestamp is too large, it's probably milliseconds
                    if ts > 1e10:  # If greater than 10 billion, likely milliseconds
                        return datetime.fromtimestamp(ts / 1000)
                    else:
                        return datetime.fromtimestamp(ts)
                except:
                    return None
            
            df['device_datetime'] = df['device_timestamp'].apply(convert_timestamp)
            df['aws_arrival_time'] = pd.to_datetime(df['aws_arrival_time'])
            
            # Calculate processing time in seconds
            mask = df['device_datetime'].notna() & df['aws_arrival_time'].notna()
            if mask.any():
                df.loc[mask, 'processing_time_sec'] = (
                    df.loc[mask, 'aws_arrival_time'] - df.loc[mask, 'device_datetime']
                ).dt.total_seconds()
                
                stats['processing_time_avg'] = float(df['processing_time_sec'].mean(skipna=True))
                stats['processing_time_min'] = float(df['processing_time_sec'].min(skipna=True))
                stats['processing_time_max'] = float(df['processing_time_sec'].max(skipna=True))
        except:
            pass
    
    # Data time range
    if 'aws_arrival_time' in df.columns:
        try:
            df['aws_arrival_time'] = pd.to_datetime(df['aws_arrival_time'])
            time_range = df['aws_arrival_time'].max() - df['aws_arrival_time'].min()
            stats['data_time_range_hours'] = float(time_range.total_seconds() / 3600)
            stats['data_time_range_days'] = float(time_range.total_seconds() / (3600 * 24))
        except:
            stats['data_time_range_hours'] = 0.0
            stats['data_time_range_days'] = 0.0
    
    return stats

def create_trend_charts(df):
    """Create trend charts for sensor data"""
    if len(df) < 2:
        return None
    
    # Ensure we have datetime column
    if 'aws_arrival_time' not in df.columns:
        return None
    
    # Sort by time
    df_sorted = df.sort_values('aws_arrival_time')
    
    # Create subplots
    fig = make_subplots(
        rows=3, cols=1,
        subplot_titles=('Temperature Trend (°C)', 'Humidity Trend (%)', 'Light Intensity Trend (lux)'),
        vertical_spacing=0.15,
        shared_xaxes=True
    )
    
    # Temperature trend
    if 'temperature_c' in df_sorted.columns:
        df_sorted['temperature_c'] = pd.to_numeric(df_sorted['temperature_c'], errors='coerce')
        fig.add_trace(
            go.Scatter(
                x=df_sorted['aws_arrival_time'],
                y=df_sorted['temperature_c'],
                mode='lines+markers',
                name='Temperature',
                line=dict(color='red', width=2),
                marker=dict(size=4, color='red'),
                hovertemplate='Time: %{x}<br>Temp: %{y:.2f}°C<extra></extra>'
            ),
            row=1, col=1
        )
    
    # Humidity trend
    if 'humidity_percent' in df_sorted.columns:
        df_sorted['humidity_percent'] = pd.to_numeric(df_sorted['humidity_percent'], errors='coerce')
        fig.add_trace(
            go.Scatter(
                x=df_sorted['aws_arrival_time'],
                y=df_sorted['humidity_percent'],
                mode='lines+markers',
                name='Humidity',
                line=dict(color='blue', width=2),
                marker=dict(size=4, color='blue'),
                hovertemplate='Time: %{x}<br>Humidity: %{y:.2f}%<extra></extra>'
            ),
            row=2, col=1
        )
    
    # Light intensity trend
    if 'light_intensity_lux' in df_sorted.columns:
        df_sorted['light_intensity_lux'] = pd.to_numeric(df_sorted['light_intensity_lux'], errors='coerce')
        fig.add_trace(
            go.Scatter(
                x=df_sorted['aws_arrival_time'],
                y=df_sorted['light_intensity_lux'],
                mode='lines+markers',
                name='Light Intensity',
                line=dict(color='orange', width=2),
                marker=dict(size=4, color='orange'),
                hovertemplate='Time: %{x}<br>Light: %{y:.2f} lux<extra></extra>'
            ),
            row=3, col=1
        )
    
    # Update layout
    fig.update_xaxes(title_text="Time", row=3, col=1)
    fig.update_yaxes(title_text="°C", row=1, col=1)
    fig.update_yaxes(title_text="%", row=2, col=1)
    fig.update_yaxes(title_text="lux", row=3, col=1)
    
    fig.update_layout(
        height=700,
        showlegend=True,
        title_text=f"Historical Sensor Data Trends (Latest {len(df)} data points)",
        title_x=0.5,
        hovermode='x unified',
        margin=dict(t=100, b=80)
    )
    
    return fig

def create_statistics_display(stats):
    """Create visual display of statistics"""
    
    st.subheader("Data Statistics Summary")
    
    # Create columns for metrics
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.markdown("**Temperature Statistics**")
        st.metric("Average", f"{stats.get('temperature_c_avg', 0):.2f} °C")
        st.metric("Minimum", f"{stats.get('temperature_c_min', 0):.2f} °C")
        st.metric("Maximum", f"{stats.get('temperature_c_max', 0):.2f} °C")
        
        st.markdown("**Humidity Statistics**")
        st.metric("Average", f"{stats.get('humidity_percent_avg', 0):.2f} %")
        st.metric("Minimum", f"{stats.get('humidity_percent_min', 0):.2f} %")
        st.metric("Maximum", f"{stats.get('humidity_percent_max', 0):.2f} %")
    
    with col2:
        st.markdown("**Light Intensity Statistics**")
        st.metric("Average", f"{stats.get('light_intensity_lux_avg', 0):.2f} lux")
        st.metric("Minimum", f"{stats.get('light_intensity_lux_min', 0):.2f} lux")
        st.metric("Maximum", f"{stats.get('light_intensity_lux_max', 0):.2f} lux")
        
        if 'processing_time_avg' in stats:
            st.markdown("**Processing Time**")
            st.metric("Average", f"{stats.get('processing_time_avg', 0):.3f} sec")
            st.metric("Minimum", f"{stats.get('processing_time_min', 0):.3f} sec")
            st.metric("Maximum", f"{stats.get('processing_time_max', 0):.3f} sec")
    
    with col3:
        st.markdown("**System Statistics**")
        st.metric("Total Records", f"{stats.get('total_records', 0)}")
        
        if 'data_time_range_hours' in stats:
            st.metric("Data Time Range", f"{stats.get('data_time_range_hours', 0):.2f} hours")
        
        st.markdown("**Pressure Statistics**")
        st.metric("Average", f"{stats.get('pressure_hpa_avg', 0):.2f} hPa")
        st.metric("WiFi RSSI Avg", f"{stats.get('rssi_avg', 0):.1f} dBm")

def create_status_distribution(df):
    """Create distribution charts for status fields"""
    
    st.subheader("Status Distributions")
    
    col1, col2, col3 = st.columns(3)
    
    # Movement status distribution
    if 'movement_status' in df.columns:
        with col1:
            movement_counts = df['movement_status'].value_counts()
            if len(movement_counts) > 0:
                fig1 = go.Figure(data=[go.Pie(
                    labels=movement_counts.index,
                    values=movement_counts.values,
                    hole=.3,
                    textinfo='label+percent'
                )])
                fig1.update_layout(title_text="Movement Status", height=300)
                st.plotly_chart(fig1, use_container_width=True)
    
    # Light status distribution
    if 'light_status' in df.columns:
        with col2:
            light_counts = df['light_status'].value_counts()
            if len(light_counts) > 0:
                fig2 = go.Figure(data=[go.Pie(
                    labels=light_counts.index,
                    values=light_counts.values,
                    hole=.3,
                    textinfo='label+percent'
                )])
                fig2.update_layout(title_text="Light Status", height=300)
                st.plotly_chart(fig2, use_container_width=True)
    
    # Object detection distribution
    if 'object_status' in df.columns:
        with col3:
            object_counts = df['object_status'].value_counts()
            if len(object_counts) > 0:
                fig3 = go.Figure(data=[go.Pie(
                    labels=object_counts.index,
                    values=object_counts.values,
                    hole=.3,
                    textinfo='label+percent'
                )])
                fig3.update_layout(title_text="Object Detection", height=300)
                st.plotly_chart(fig3, use_container_width=True)

def main():
    st.set_page_config(
        page_title="ESP32 Historical Data Analysis",
        page_icon="📊",
        layout="wide"
    )
    
    st.title("ESP32 Historical Sensor Data Analysis")
    st.markdown("---")
    
    # S3 Configuration
    S3_BUCKET = "esp32-sensor-data-smart-home-group2"
    S3_PREFIX = "sensor-data/"
    DEFAULT_DATA_LIMIT = 500
    
    # Sidebar controls
    with st.sidebar:
        st.header("Analysis Configuration")
        
        data_limit = st.slider(
            "Number of LATEST data points to analyze",
            min_value=50,
            max_value=2000,
            value=DEFAULT_DATA_LIMIT,
            step=50,
            help="Selects the N most recent data points from S3"
        )
        
        load_button = st.button("📊 Load Data from S3", use_container_width=True, type="primary")
        
        st.markdown("---")
        st.info("**Data Selection:**\nThe system loads the LATEST data points first, sorted by file creation time in S3.")
        
        # Back to real-time dashboard button
        if st.button("⬅ Back to Real-time Dashboard", use_container_width=True):
            js = "window.open('http://52.65.110.18:8501', '_blank');"
            st.components.v1.html(f"<script>{js}</script>")
    
    # Initialize session state
    if 'processed_data' not in st.session_state:
        st.session_state.processed_data = None
    if 'statistics' not in st.session_state:
        st.session_state.statistics = None
    if 'loaded_count' not in st.session_state:
        st.session_state.loaded_count = 0
    
    # Main content
    if load_button or st.session_state.processed_data is not None:
        if load_button:
            # Clear previous data
            st.session_state.processed_data = None
            st.session_state.statistics = None
            
            with st.spinner(f"Loading {data_limit} LATEST data points from S3..."):
                try:
                    # Get LATEST S3 files (newest first)
                    files = get_latest_s3_files(S3_BUCKET, S3_PREFIX, data_limit)
                    
                    if not files:
                        st.error("No data files found in S3 bucket")
                        return
                    
                    st.info(f"Found {len(files)} latest files in S3 bucket")
                    
                    # Process each file
                    all_metrics = []
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    for i, file in enumerate(files):
                        # Read file
                        file_data = read_s3_file(S3_BUCKET, file['Key'])
                        
                        if file_data:
                            # Extract metrics
                            metrics = extract_metrics_from_data(file_data)
                            if metrics:
                                all_metrics.append(metrics)
                        
                        # Update progress
                        progress = (i + 1) / len(files)
                        progress_bar.progress(progress)
                        status_text.text(f"Processing file {i+1}/{len(files)}: {file['Key']}")
                    
                    progress_bar.empty()
                    status_text.empty()
                    
                    if not all_metrics:
                        st.error("Could not process any data files")
                        return
                    
                    # Create DataFrame
                    df = pd.DataFrame(all_metrics)
                    
                    # Calculate statistics
                    stats = calculate_statistics(df)
                    
                    # Store in session state
                    st.session_state.processed_data = df
                    st.session_state.statistics = stats
                    st.session_state.loaded_count = len(df)
                    
                    st.success(f"✅ Successfully processed {len(df)} LATEST data points")
                    
                except Exception as e:
                    st.error(f"Error loading data: {str(e)}")
                    return
        
        # Display data if available
        if st.session_state.processed_data is not None:
            df = st.session_state.processed_data
            stats = st.session_state.statistics
            
            # Show data summary
            st.subheader(f"Data Summary: {st.session_state.loaded_count} Latest Records")
            
            # 1. Display statistics
            create_statistics_display(stats)
            
            st.markdown("---")
            
            # 2. Display trend charts
            st.subheader("Sensor Data Trends")
            trend_fig = create_trend_charts(df)
            if trend_fig:
                st.plotly_chart(trend_fig, use_container_width=True)
            else:
                st.info("Not enough data points for trend analysis")
            
            # 3. Display status distributions
            if len(df) > 0:
                create_status_distribution(df)
            
            # 4. Raw data view
            with st.expander("📋 View Processed Data Table"):
                # Show sample of data
                st.dataframe(df.head(100), use_container_width=True)
                
                # Show data info
                st.markdown(f"**Data Information:**")
                st.markdown(f"- Total records: {len(df)}")
                st.markdown(f"- Time range: From {df['aws_arrival_time'].min()} to {df['aws_arrival_time'].max()}")
                st.markdown(f"- Device ID: {df['device_id'].unique()}")
                
                # Download option
                csv = df.to_csv(index=False)
                st.download_button(
                    label="📥 Download Data as CSV",
                    data=csv,
                    file_name=f"sensor_historical_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                    use_container_width=True
                )
            
            # 5. Detailed statistics
            with st.expander("📊 Detailed Statistics Table"):
                # Create detailed stats table
                detailed_stats = []
                
                # Add numeric stats
                for key, value in stats.items():
                    if not key.endswith('_counts'):
                        if isinstance(value, (int, np.integer)):
                            detailed_stats.append({
                                'Metric': key.replace('_', ' ').title(),
                                'Value': str(value)
                            })
                        elif isinstance(value, float):
                            detailed_stats.append({
                                'Metric': key.replace('_', ' ').title(),
                                'Value': f"{value:.4f}"
                            })
                        else:
                            detailed_stats.append({
                                'Metric': key.replace('_', ' ').title(),
                                'Value': str(value)
                            })
                
                # Add categorical counts
                for key, value in stats.items():
                    if key.endswith('_counts') and isinstance(value, dict):
                        metric_name = key.replace('_counts', '').replace('_', ' ').title()
                        for status, count in value.items():
                            detailed_stats.append({
                                'Metric': f"{metric_name}: {status}",
                                'Value': str(count)
                            })
                
                if detailed_stats:
                    stats_df = pd.DataFrame(detailed_stats)
                    # Use st.dataframe instead of st.table to avoid Arrow serialization issues
                    st.dataframe(stats_df, use_container_width=True)
                else:
                    st.info("No detailed statistics available")
    
    else:
        # Initial state - show instructions
        st.info("""
        ### 📈 Historical Data Analysis Dashboard
        
        **How it works:**
        1. Click 'Load Data from S3' button to fetch historical data
        2. Adjust the slider to control how many **LATEST** data points to analyze
        3. View statistics, trends, and distributions
        
        **Key Features:**
        - **Latest Data First**: Always loads the most recent data points from S3
        - **Averages & Statistics**: For temperature, humidity, light, processing time, etc.
        - **Data Trends Visualization**: Line charts showing sensor data over time
        - **Status Distributions**: Pie charts for movement, light, and object status
        - **Data Export**: Download processed data as CSV
        
        **Data Selection:**
        - The system selects the **N most recent files** from S3 bucket
        - Files are sorted by LastModified timestamp (newest first)
        - Example: If you select 500, you get the 500 latest data points
        """)

if __name__ == "__main__":
    main()