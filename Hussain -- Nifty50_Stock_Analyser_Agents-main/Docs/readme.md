NIFTY 50 STOCK ANALYSER

PROJECT DESCRIPTION
The Nifty 50 Stock Analyser is an intelligent, multi-agent workflow designed to perform comprehensive financial analysis on Nifty 50 stocks. Built with LangGraph and FastAPI, the system seamlessly combines quantitative technical indicators with real-time fundamental and macroeconomic research. It provides users with actionable, easy-to-read reports delivered through a real-time streaming web interface.

KEY FEATURES
1. Multi-Agent Architecture: Utilizes specialized agents for managing queries, routing, quantitative analysis, research, and accessible reporting.
2. Real-Time Data Streaming: Streams execution status and the final report directly to the frontend using Server-Sent Events.
3. Technical Analysis: Calculates Moving Averages, RSI, MACD, ATR, CPR, and VWAP using historical local database records.
4. Fundamental Research: Fetches live market caps, PE ratios, and recent news articles using Yahoo Finance and web scraping.
5. Contextual Memory: Remembers previously mentioned stocks within the same chat session for a natural conversational flow.

PREREQUISITES
You will need Python installed on your system. The project uses a local SQLite database, so no external database server configuration is required.

INSTALLATION AND SETUP

Step 1: Navigate to the project directory in your terminal.

Step 2: Install the required dependencies.

```bash
pip install -r requirements.txt
```

Step 3: Ensure your database file named nifty50_data.db is placed in the root directory of the project.

Step 4: Set up your environment variables. Create a .env file in the root directory and add your necessary API keys, such as your OpenAI API key.

RUNNING THE APPLICATION

To start the backend server and serve the frontend, run the web server script:

```bash
python web_server.py
```

Alternatively, you can start it using Uvicorn directly:

```bash
uvicorn web_server:app --host 0.0.0.0 --port 8000 --reload
```

Once the server is running, open your web browser and navigate to http://localhost:8000 to interact with the analyser.

PROJECT STRUCTURE
- agents directory: Contains the core LangGraph nodes including the manager, router, quant, researcher, and reporter.
- tools directory: Contains the specific functions for calculating technical indicators, fetching historical DB candles, and scraping live web news.
- DB_management directory: Handles the SQLite database connections and translation of legacy query parameters.
- web_server.py: The FastAPI application that serves the frontend, manages thread IDs for memory, and handles the streaming chat API.
- graph.py: Defines the state machine, agent routing logic, and compiles the multi-agent LangGraph application.
- requirements.txt: Lists all necessary Python packages.

