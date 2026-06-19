"""
sub_agents.py — Individual specialist agents, each focused on one pipeline step.
Model: gpt-5.2 (upgraded for better code correctness and import accuracy)
"""

from __future__ import annotations
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
#from langchain_openai import OpenAI

# ── Hardened system prompt with authoritative import reference ─────────────────
CODE_SYSTEM = """You are a specialist data science Python programmer.
Generate ONLY clean, executable Python code — no explanations, no markdown fences.

══════════════════════════════════════════════════════════════
AUTHORITATIVE IMPORT REFERENCE — USE THESE EXACT PATHS ALWAYS
══════════════════════════════════════════════════════════════

# Linear models — ALL in sklearn.linear_model (NOT sklearn.stats_models, NOT sklearn.stats)
from sklearn.linear_model import LinearRegression
from sklearn.linear_model import Ridge, RidgeCV
from sklearn.linear_model import Lasso, LassoCV
from sklearn.linear_model import ElasticNet, ElasticNetCV
from sklearn.linear_model import LogisticRegression, LogisticRegressionCV
from sklearn.linear_model import SGDClassifier, SGDRegressor

# Tree models
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

# Ensemble models — ALL in sklearn.ensemble
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor
from sklearn.ensemble import AdaBoostClassifier, AdaBoostRegressor

# Preprocessing — ALL in sklearn.preprocessing
from sklearn.preprocessing import StandardScaler, MinMaxScaler, RobustScaler
from sklearn.preprocessing import LabelEncoder, OrdinalEncoder
from sklearn.preprocessing import PolynomialFeatures, PowerTransformer

# Model selection
from sklearn.model_selection import train_test_split, cross_val_score, GridSearchCV

# Metrics — ALL in sklearn.metrics
from sklearn.metrics import (mean_absolute_error, mean_squared_error, r2_score,
                              accuracy_score, precision_score, recall_score,
                              f1_score, classification_report, confusion_matrix,
                              roc_auc_score, roc_curve, silhouette_score)

# Clustering
from sklearn.cluster import KMeans, DBSCAN

# Decomposition
from sklearn.decomposition import PCA

# Imputation
from sklearn.impute import SimpleImputer

# Time series — in statsmodels (NOT sklearn)
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.statespace.sarimax import SARIMAX

══════════════════════════════════════════════════════════════
HARD RULES — NEVER VIOLATE
══════════════════════════════════════════════════════════════
1. NEVER import from sklearn.stats_models — does NOT exist.
2. NEVER import from sklearn.stats — does NOT exist.
3. RidgeCV, LassoCV, ElasticNetCV are ONLY in sklearn.linear_model.
4. NEVER use statsmodels for Ridge/Lasso/ElasticNet — use sklearn.linear_model.
5. NEVER use sklearn for ARIMA — use statsmodels.tsa.arima.model.
6. Include every import you use at the top of the code block.
7. `df` is already in scope — do NOT re-read any CSV or file.
8. Use print() for all output.
9. Save plots as base64, NEVER call plt.show():
      buf = io.BytesIO()
      plt.savefig(buf, format='png', bbox_inches='tight', facecolor='#1e2230', dpi=100)
      buf.seek(0)
      print("PLOT:" + base64.b64encode(buf.read()).decode())
      plt.close()
10. Cleaning steps: declare `global df` first line, reassign df at end.
11. Shared variables across steps: X_train, X_test, y_train, y_test, model, y_pred.
12. Wrap risky operations in try/except with clear error prints.
13. Return ONLY executable Python — no markdown fences, no prose."""


def _llm(api_key: str) -> ChatOpenAI:
    return ChatOpenAI(model="gpt-5.2-chat-latest", api_key=api_key, temperature=0.1)


def _generate_code(api_key: str, agent_name: str, task_prompt: str) -> str:
    llm = _llm(api_key)
    response = llm.invoke([
        SystemMessage(content=CODE_SYSTEM),
        HumanMessage(content=task_prompt),
    ])
    code = response.content.strip()
    if code.startswith("```"):
        lines = code.split("\n")
        start = 1
        end = len(lines) - 1 if lines[-1].strip() == "```" else len(lines)
        code = "\n".join(lines[start:end])
    return code.strip()


# ── EDA Agent ─────────────────────────────────────────────────────────────────

def eda_agent(state: dict, api_key: str) -> dict:
    prompt = f"""Exploratory Data Analysis task.

Dataset info:
{state['df_info']}

Target variable: {state['target_col']}
Analysis method: {state['method']}
Extra: {state.get('extra_instructions', 'None')}

Write Python code with these 7 sections (use print("="*55+"\\n  SECTION N\\n"+"="*55)):

SECTION 1 — Shape & Types: df.shape, dtypes, missing count & % per column
SECTION 2 — Descriptive Stats: df.describe(include='all'), skewness for numeric cols
SECTION 3 — Target Analysis: distribution stats; histogram/bar chart (save as PLOT:)
SECTION 4 — Correlations: pearson heatmap (save as PLOT:); top 10 corr with target
SECTION 5 — Categorical Columns: value_counts top 5 per object/category column
SECTION 6 — Outlier Detection: IQR method per numeric col; print outlier counts
SECTION 7 — Quality Summary: duplicates count; summary table col|dtype|null%|n_unique|outliers"""

    code = _generate_code(api_key, "eda_agent", prompt)
    return {
        "steps": [{"agent": "eda_agent", "title": "Exploratory Data Analysis",
                   "description": "Full data profile: distributions, nulls, correlations, skewness, outliers.",
                   "code": code, "status": "pending", "output": "", "icon": "🔍"}],
        "orchestrator_log": ["[EDA Agent] EDA code generated (7 sections)."],
        "messages": [AIMessage(content="EDA Agent: Generated comprehensive EDA code.")],
    }


# ── Cleaning Agent ────────────────────────────────────────────────────────────

def cleaning_agent(state: dict, api_key: str) -> dict:
    prompt = f"""Data Cleaning & Preprocessing task.

Dataset info:
{state['df_info']}

Target variable: {state['target_col']}
Analysis method: {state['method']}

Write Python code following these exact steps:

1. global df  ← FIRST line always

2. DUPLICATES: drop exact duplicates; print count dropped

3. MISSING VALUES:
   from sklearn.impute import SimpleImputer
   - Numeric cols (except target): SimpleImputer(strategy='median')
   - Categorical/object cols: SimpleImputer(strategy='most_frequent')
   - Drop columns where null% > 40; print before/after null summary

4. ENCODING categorical features (NOT target):
   - Use pd.get_dummies(df, columns=[...], drop_first=True)
   - If target is categorical: LabelEncoder from sklearn.preprocessing

5. OUTLIER CLIPPING (numeric features, NOT target):
   - Clip at [Q1 - 1.5*IQR, Q3 + 1.5*IQR] for each numeric feature

6. TYPE FIXING: target = float for regression, int for classification

7. Print original shape vs final shape, final dtypes
8. df = cleaned_df  ← LAST line, reassign global df"""

    code = _generate_code(api_key, "cleaning_agent", prompt)
    return {
        "steps": [{"agent": "cleaning_agent", "title": "Data Cleaning & Preprocessing",
                   "description": "Missing values, encoding, outlier clipping, type correction.",
                   "code": code, "status": "pending", "output": "", "icon": "🧹"}],
        "orchestrator_log": ["[Cleaning Agent] Cleaning code generated."],
        "messages": [AIMessage(content="Cleaning Agent: Generated preprocessing code.")],
    }


# ── Feature Engineering Agent ─────────────────────────────────────────────────

def feature_agent(state: dict, api_key: str) -> dict:
    prompt = f"""Feature Engineering and Train/Test Split task.

Dataset info:
{state['df_info']}

Target: {state['target_col']}
Method: {state['method']}

Write Python code:

1. X = df.drop(columns=['{state['target_col']}'])
   y = df['{state['target_col']}']

2. SKEW CORRECTION: apply np.log1p() to numeric cols in X where abs(skewness) > 1.0
   Print which columns were transformed.

3. TRAIN/TEST SPLIT:
   from sklearn.model_selection import train_test_split
   test_size=0.2, random_state=42
   stratify=y only if classification (y.nunique() <= 20 and y.dtype in int types)

4. SCALING (only if method contains Ridge/Lasso/ElasticNet/Regulariz/KMeans/PCA):
   from sklearn.preprocessing import StandardScaler
   scaler = StandardScaler()
   X_train = scaler.fit_transform(X_train)
   X_test  = scaler.transform(X_test)

5. Print: X_train.shape, X_test.shape, y_train.shape, y_test.shape
   Print feature names (list(X.columns))
   Print class distribution if classification

Store variables: X_train, X_test, y_train, y_test"""

    code = _generate_code(api_key, "feature_agent", prompt)
    return {
        "steps": [{"agent": "feature_agent", "title": "Feature Engineering & Train/Test Split",
                   "description": "Skew correction, scaling for regularization, 80/20 split.",
                   "code": code, "status": "pending", "output": "", "icon": "⚙️"}],
        "orchestrator_log": ["[Feature Agent] Feature engineering code generated."],
        "messages": [AIMessage(content="Feature Agent: Generated feature engineering code.")],
    }


# ── Model Training Agent ──────────────────────────────────────────────────────

# Exact correct import + instantiation snippets — injected verbatim into the prompt
MODEL_IMPORT_MAP = {
    "linear regression":     "from sklearn.linear_model import LinearRegression\nmodel = LinearRegression()",
    "ridge":                 "from sklearn.linear_model import RidgeCV\nimport numpy as np\nmodel = RidgeCV(alphas=np.logspace(-4, 4, 50), cv=5)",
    "lasso":                 "from sklearn.linear_model import LassoCV\nimport numpy as np\nmodel = LassoCV(alphas=np.logspace(-4, 4, 50), cv=5, max_iter=10000)",
    "elasticnet":            "from sklearn.linear_model import ElasticNetCV\nimport numpy as np\nmodel = ElasticNetCV(alphas=np.logspace(-4, 4, 50), l1_ratio=[.1,.5,.7,.9,.95,1], cv=5, max_iter=10000)",
    "logistic regression":   "from sklearn.linear_model import LogisticRegression\nmodel = LogisticRegression(max_iter=1000, random_state=42)",
    "regularized logistic":  "from sklearn.linear_model import LogisticRegressionCV\nmodel = LogisticRegressionCV(Cs=10, cv=5, max_iter=1000, random_state=42)",
    "decision tree":         "from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor\n# choose classifier or regressor based on y.nunique()",
    "random forest":         "from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor\n# choose classifier or regressor based on y.nunique()",
    "gradient boosting":     "from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor\n# choose classifier or regressor based on y.nunique()",
    "k-means":               "from sklearn.cluster import KMeans\nmodel = KMeans(n_clusters=3, init='k-means++', random_state=42, n_init=10)",
    "pca":                   "from sklearn.decomposition import PCA\nn_components = min(10, X_train.shape[1])\nmodel = PCA(n_components=n_components, random_state=42)",
    "arima":                 "from statsmodels.tsa.arima.model import ARIMA\n# fit ARIMA(p,d,q) — determine order from ACF/PACF",
}

def model_agent(state: dict, api_key: str) -> dict:
    method_lower = state['method'].lower()
    import_hint = next(
        (snippet for key, snippet in MODEL_IMPORT_MAP.items() if key in method_lower),
        f"# Select the correct sklearn class for: {state['method']}"
    )

    prompt = f"""Model Training task.

Method: {state['method']}
Target variable: {state['target_col']}
X_train, X_test, y_train, y_test are already in scope.

MANDATORY — use EXACTLY this import and instantiation (copy it verbatim):
──────────────────────────────────────────────────────
{import_hint}
──────────────────────────────────────────────────────

Write Python code to:

1. Copy the exact import above — do NOT change the module path.

2. For tree/forest/boosting: pick classifier vs regressor by checking
   if y_train.nunique() <= 20 and y_train.dtype.kind in ('i','u'):
       use Classifier  (params: random_state=42, max_depth=6 for DT; n_estimators=200 for forests)
   else:
       use Regressor

3. Fit:
   - Supervised: model.fit(X_train, y_train)
   - Unsupervised (KMeans, PCA): model.fit(X_train)

4. Post-fit reporting:
   - RidgeCV:          print(f"Best alpha: {{model.alpha_}}")
   - LassoCV:          print(f"Best alpha: {{model.alpha_}}, zero coefs: {{(model.coef_==0).sum()}}")
   - ElasticNetCV:     print(f"Best alpha: {{model.alpha_}}, best l1_ratio: {{model.l1_ratio_}}")
   - LogisticRegrCV:   print(f"Best C: {{model.C_}}")
   - Tree/Forest:      print top-10 feature importances
   - PCA:              print explained_variance_ratio_ cumulative

5. For Ridge or Lasso only — plot coefficient path across alphas (save as PLOT:)

6. Store trained model as: model"""

    code = _generate_code(api_key, "model_agent", prompt)
    return {
        "steps": [{"agent": "model_agent", "title": f"Model Training · {state['method']}",
                   "description": f"Train {state['method']} with verified imports and hyperparameters.",
                   "code": code, "status": "pending", "output": "", "icon": "🤖"}],
        "orchestrator_log": [f"[Model Agent] Training code generated for {state['method']}."],
        "messages": [AIMessage(content=f"Model Agent: Training code for {state['method']} ready.")],
    }


# ── Evaluation Agent ──────────────────────────────────────────────────────────

def eval_agent(state: dict, api_key: str) -> dict:
    prompt = f"""Model Evaluation & Diagnostics task.

Method: {state['method']}
Target: {state['target_col']}
In scope: model, X_train, X_test, y_train, y_test

Use ONLY these exact imports for metrics:
from sklearn.metrics import (mean_absolute_error, mean_squared_error, r2_score,
                              accuracy_score, precision_score, recall_score,
                              f1_score, classification_report, confusion_matrix,
                              roc_auc_score, roc_curve, silhouette_score)
import numpy as np

Write Python code:

1. y_pred = model.predict(X_test)

2. REGRESSION (Linear/Ridge/Lasso/ElasticNet/any Regression):
   - MAE, MSE, RMSE=np.sqrt(MSE), R², Adjusted-R²=1-(1-R²)*(n-1)/(n-p-1)
   - Plots (save each as PLOT:): residuals vs predicted, residual histogram, actual vs predicted

3. CLASSIFICATION (Logistic/Decision Tree/Forest/Boosting):
   - accuracy, precision/recall/F1 (weighted average)
   - Full classification_report
   - Confusion matrix heatmap (save as PLOT:)
   - ROC curve if binary classification (save as PLOT:)

4. CLUSTERING (KMeans):
   from sklearn.metrics import silhouette_score
   - model.inertia_, silhouette_score(X_test, model.predict(X_test))
   - Cluster size bar chart (save as PLOT:)

5. FEATURE IMPORTANCE (wrap in try/except):
   - If model has feature_importances_: horizontal bar chart top 15 (save as PLOT:)
   - If model has coef_: horizontal bar chart of coefficients (save as PLOT:)

6. Store: y_pred"""

    code = _generate_code(api_key, "eval_agent", prompt)
    return {
        "steps": [{"agent": "eval_agent", "title": "Model Evaluation & Diagnostics",
                   "description": "Metrics, residual plots, confusion matrix, feature importance.",
                   "code": code, "status": "pending", "output": "", "icon": "📊"}],
        "orchestrator_log": ["[Eval Agent] Evaluation code generated with verified metric imports."],
        "messages": [AIMessage(content="Eval Agent: Evaluation code ready.")],
    }


# ── Report Agent ──────────────────────────────────────────────────────────────

def report_agent(state: dict, api_key: str) -> dict:
    prompt = f"""Results Collection task.

Method: {state['method']}
Target: {state['target_col']}
In scope: model, y_pred, y_test, X_train, X_test, df

Write Python code that prints a structured summary between REPORT_START and REPORT_END.
Wrap every metric in try/except so the step never crashes if a variable is missing.

Use ONLY these imports:
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.metrics import accuracy_score, f1_score
import numpy as np

Print format (one per line, inside markers):
REPORT_START
DATASET_SHAPE: <value>
TARGET_COLUMN: {state['target_col']}
METHOD: {state['method']}
MODEL_TYPE: <type(model).__name__>
N_TRAIN: <X_train.shape[0]>
N_TEST: <X_test.shape[0]>
N_FEATURES: <X_train.shape[1]>
MAE: <value or N/A>
RMSE: <value or N/A>
R2: <value or N/A>
ACCURACY: <value or N/A>
F1_WEIGHTED: <value or N/A>
TOP_FEATURES: <comma-separated top 5 feature names or N/A>
REPORT_END"""

    code = _generate_code(api_key, "report_agent", prompt)
    return {
        "steps": [{"agent": "report_agent", "title": "Results Collection",
                   "description": "Consolidate all metrics and findings for the final report.",
                   "code": code, "status": "pending", "output": "", "icon": "📋"}],
        "orchestrator_log": ["[Report Agent] Results collection code generated."],
        "messages": [AIMessage(content="Report Agent: Results collection code ready.")],
    }


# ── Agent registry ────────────────────────────────────────────────────────────

AGENT_REGISTRY = {
    "eda_agent":      eda_agent,
    "cleaning_agent": cleaning_agent,
    "feature_agent":  feature_agent,
    "model_agent":    model_agent,
    "eval_agent":     eval_agent,
    "report_agent":   report_agent,
}

AGENT_META = {
    "eda_agent":      {"label": "EDA Agent",        "icon": "🔍", "color": "#7c6af7"},
    "cleaning_agent": {"label": "Cleaning Agent",   "icon": "🧹", "color": "#4ecdc4"},
    "feature_agent":  {"label": "Feature Agent",    "icon": "⚙️", "color": "#f7b731"},
    "model_agent":    {"label": "Model Agent",       "icon": "🤖", "color": "#ff6b6b"},
    "eval_agent":     {"label": "Evaluation Agent", "icon": "📊", "color": "#2ecc71"},
    "report_agent":   {"label": "Report Agent",     "icon": "📋", "color": "#a29bfe"},
    "orchestrator":   {"label": "Orchestrator",     "icon": "🧠", "color": "#fd79a8"},
}
