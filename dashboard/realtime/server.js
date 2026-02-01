const express = require('express');
const { S3Client, ListObjectsV2Command, GetObjectCommand } = require('@aws-sdk/client-s3');
const path = require('path');
const cors = require('cors');
const app = express();
const PORT = 3000;

// AWS S3 Configuration
const s3Client = new S3Client({
    region: 'eu-north-1'
});

const BUCKET_NAME = 'esp32-sensor-data-smart-home-group2';

// Middleware
app.use(express.static('public'));
app.use(express.json());
app.use(cors());

// Serve dashboard
app.get('/', (req, res) => {
    res.sendFile(path.join(__dirname, 'public', 'dashboard.html'));
});

// API to get latest sensor data from S3
app.get('/api/sensor-data', async (req, res) => {
    try {
        const listCommand = new ListObjectsV2Command({
            Bucket: BUCKET_NAME,
            Prefix: 'sensor-data/',
            MaxKeys: 20  // Get last 20 files for better historical data
        });
        
        const listResult = await s3Client.send(listCommand);
        
        if (!listResult.Contents || listResult.Contents.length === 0) {
            return res.json({ data: [], message: 'No data found' });
        }

        // Sort by latest first and take multiple files
        const recentObjects = listResult.Contents
            .sort((a, b) => new Date(b.LastModified) - new Date(a.LastModified))
            .slice(0, 10);  // Get last 10 files

        let allData = [];
        
        // Read multiple recent files
        for (const object of recentObjects) {
            try {
                const getCommand = new GetObjectCommand({
                    Bucket: BUCKET_NAME,
                    Key: object.Key
                });

                const getResult = await s3Client.send(getCommand);
                const data = await streamToString(getResult.Body);
                
                // Parse JSON data from file
                const jsonData = data.trim().split('\n')
                    .map(line => {
                        try {
                            return JSON.parse(line);
                        } catch (e) {
                            return null;
                        }
                    })
                    .filter(item => item !== null);
                
                allData = [...allData, ...jsonData];
            } catch (fileError) {
                console.error(`Error reading file ${object.Key}:`, fileError);
            }
        }

        // Sort all data by timestamp
        allData.sort((a, b) => (a.timestamp || 0) - (b.timestamp || 0));

        res.json({
            data: allData,
            lastUpdated: new Date().toISOString(),
            totalRecords: allData.length,
            filesProcessed: recentObjects.length
        });

    } catch (error) {
        console.error('Error fetching sensor data:', error);
        res.status(500).json({ error: 'Failed to fetch sensor data' });
    }
});



// Helper function to stream S3 response to string
function streamToString(stream) {
    return new Promise((resolve, reject) => {
        const chunks = [];
        stream.on('data', chunk => chunks.push(chunk));
        stream.on('error', reject);
        stream.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    });
}

// Health check
app.get('/health', (req, res) => {
    res.json({ status: 'OK', timestamp: new Date().toISOString() });
});

app.listen(PORT, '0.0.0.0', () => {
    console.log(`Sensor Dashboard running on port ${PORT}`);
    console.log(`Access via: http://YOUR_EC2_IP:${PORT}`);
});
