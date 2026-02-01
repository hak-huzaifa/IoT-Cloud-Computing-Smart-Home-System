class SensorDashboard {
    constructor() {
        this.charts = {};
        this.currentData = null;
        this.historicalData = [];
        this.init();
    }

    init() {
        this.createCharts();
        this.loadData();
        setInterval(() => this.loadData(), 5000);
    }

    createCharts() {
        const envCtx = document.getElementById('environmentChart').getContext('2d');
        this.charts.environment = new Chart(envCtx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [
                    {
                        label: 'Temperature (°C)',
                        data: [],
                        borderColor: '#e53e3e',
                        backgroundColor: 'rgba(229, 62, 62, 0.1)',
                        tension: 0.4,
                        fill: true
                    },
                    {
                        label: 'Humidity (%)',
                        data: [],
                        borderColor: '#3182ce',
                        backgroundColor: 'rgba(49, 130, 206, 0.1)',
                        tension: 0.4,
                        fill: true
                    }
                ]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: { position: 'top' }
                }
            }
        });
    }

	async loadData() {
    		try {// Add cache-busting parameter
        		const response = await fetch(`/api/sensor-data?t=${Date.now()}`);
	        	const result = await response.json();
		        if (result.data && result.data.length > 0) {
		            this.currentData = result.data[result.data.length - 1];
		            this.historicalData = result.data;
		            this.updateDashboard();
		            console.log(`Loaded ${result.data.length} records from ${result.filesProcessed} files`);
		        }
		    } catch (error) {
		        console.error('Error loading data:', error);
	    }
	}
    updateDashboard() {
        if (!this.currentData) return;
        this.updateMetrics();
        this.updateCharts();
        document.getElementById('update-time').textContent = new Date().toLocaleString();
    }

    updateMetrics() {
        const data = this.currentData;
        const metricsContainer = document.getElementById('current-metrics');
        
        const metrics = [
            { label: 'Temperature', value: `${data.temperature_c?.toFixed(1) || 'N/A'}°C`, class: 'temperature' },
            { label: 'Humidity', value: `${data.humidity_percent?.toFixed(1) || 'N/A'}%`, class: 'humidity' },
            { label: 'Light', value: `${data.light_intensity_lux?.toFixed(1) || 'N/A'} lux`, class: 'light' },
            { label: 'Pressure', value: `${data.pressure_hpa?.toFixed(1) || 'N/A'} hPa`, class: 'light' },
            { label: 'Object', value: data.object_status || 'N/A', class: 'movement' },
            { label: 'Movement', value: data.movement_status || 'N/A', class: 'movement' }
        ];

        metricsContainer.innerHTML = metrics.map(metric => `
            <div class="card">
                <h3>${metric.label}</h3>
                <div class="metric ${metric.class}">
                    <span class="metric-value">${metric.value}</span>
                </div>
            </div>
        `).join('');
    }

    updateCharts() {
        const recentData = this.historicalData.slice(-20);
        this.charts.environment.data.labels = recentData.map((d, i) => `Reading ${i + 1}`);
        this.charts.environment.data.datasets[0].data = recentData.map(d => d.temperature_c);
        this.charts.environment.data.datasets[1].data = recentData.map(d => d.humidity_percent);
        this.charts.environment.update();
    }
}

document.addEventListener('DOMContentLoaded', () => {
    new SensorDashboard();
});
