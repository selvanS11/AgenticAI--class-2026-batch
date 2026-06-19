# NPA Management Tool

NPA Management Tool is a Streamlit web app for NPA (Non-Performing Asset) analysis. It combines a master agent that auto-routes requests with an advanced RAG pipeline over the bank policy document to deliver policy Q&A, account recommendations, and branch-level analytics.

## Key Features
- Master agent auto-routing: enter an account number, branch code, or a policy question in one chat.
- Policy Q&A with grounded answers and source references from the policy PDF.
- Account recommendation engine that produces corrective actions, OTS guidance, and upgrade paths.
- Branch analysis with NPA ratios, top accounts, scheme-wise breakdown, and consolidated reporting.

## Project Structure
- `app.py` - Streamlit UI (master agent + manual tools)
- `src/rag_setup.py` - RAG pipeline (hybrid retrieval, parent-child chunks, reranking, query decomposition)
- `src/action_recommendation.py` - account analysis and OTS recommendations
- `src/branch_analysis.py` - branch and portfolio analytics
- `data/npa_policy.pdf` - policy document used for RAG
- `data/accounts.csv` - account dataset for recommendations and analytics
- `config/.env` - environment variables

## Setup
1. Place the policy document at `data/npa_policy.pdf`.
2. Create `config/.env` with your API keys:
   ```
   OPENAI_API_KEY=your_actual_api_key
   COHERE_API_KEY=optional_for_rerank
   ```
3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

## Run Locally
```bash
streamlit run app.py
```
Streamlit defaults to port 8501. If you want port 8087, set `STREAMLIT_SERVER_PORT=8087`.

## Run with Docker
Build and run locally:
```bash
docker build -t npa_management_tool .
docker run --env-file config/.env -p 8087:8087 npa_management_tool
```

Or use docker-compose (update the image if needed):
```bash
docker compose up
```

## Data Notes
The app expects `data/accounts.csv` with these columns:
- `account_number`
- `branch_code`
- `npa_status`
- `outstanding_amount`
- `days_past_due`
- `security_amount`
- `scheme`
- `customer`
- `limit`

NPA status categories used in the app:
- Sub-Standard
- Doubtful I / Doubtful II / Doubtful III
- Loss Asset

If you use different codes or labels, update the maps in `src/action_recommendation.py` and `src/branch_analysis.py`.

## Limitations
- Account data is currently loaded from CSV (mock data). Replace `data/accounts.csv` with your real data source.
- Policy answers are limited to the contents of `data/npa_policy.pdf`.
