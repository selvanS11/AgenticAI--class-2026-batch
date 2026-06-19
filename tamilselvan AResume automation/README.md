# Vision Aid Job Agent

AI-powered LinkedIn job search and application assistant.

## Features
- Automated LinkedIn job search
- AI-powered job matching
- Resume analysis
- Easy Apply automation
- Application tracking

## Prerequisites
- Docker and Docker Compose installed
- LinkedIn account

## Quick Start

### 1. Build Docker Image
```bash
docker-compose build
```

### 2. Run the Application
```bash
docker-compose up -d
```

### 3. Access the Application
Open your browser and go to: http://localhost:85

### 4. First Time Setup
1. Create an account in the app
2. Upload your resume
3. Click "Find Jobs"
4. When prompted, login to LinkedIn manually in the browser
5. Your login will be saved for future use

## Manual Docker Commands

### Build Image
```bash
docker build -t job-agent .
```

### Run Container
```bash
docker run -d -p 85:8501 -p 8765:8765 \
  -v $(pwd)/AutomationProfile:/app/AutomationProfile \
  -v $(pwd)/jobapp.db:/app/jobapp.db \
  job-agent
```

### View Logs
```bash
docker-compose logs -f
```

### Stop Application
```bash
docker-compose down
```

## Environment Variables

Create a `.env` file with:
```
DATABASE_URL=sqlite:///./jobapp.db
```

## Ports
- 85: Streamlit web interface (external)
- 8765: MCP automation server

## Data Persistence
- `AutomationProfile/`: Browser profile with LinkedIn login
- `jobapp.db`: Application database

## Troubleshooting

### LinkedIn Login Issues
If you're not logged in:
1. Click "Open LinkedIn Login Page"
2. Login manually in the browser
3. Click "I have logged in — Continue to search"

### Browser Not Opening
The browser runs inside Docker. For GUI access, you may need to:
- Use VNC or X11 forwarding
- Or run the app locally without Docker

## Local Development (Without Docker)

1. Install dependencies:
```bash
pip install -r requirements.txt
playwright install chromium
```

2. Start MCP server:
```bash
python mcp_server.py
```

3. Start Streamlit (in another terminal):
```bash
streamlit run app.py
```

## Support
For issues, check the logs:
```bash
docker-compose logs
```
