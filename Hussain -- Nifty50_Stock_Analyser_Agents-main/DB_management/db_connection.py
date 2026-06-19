import sqlite3
import os

# Points to the new nifty50_data.db file in the root of your project
_PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.path.join(_PROJECT_ROOT, "nifty50_data.db")

def execute_select_query(query: str, params=None):
    """
    Executes a SELECT query on the local SQLite database and returns the results 
    as a list of dictionaries, exactly like the TiDB setup did.
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        # This makes SQLite return rows that act like dictionaries
        conn.row_factory = sqlite3.Row 
        cursor = conn.cursor()
        
        # SQLite uses '?' for parameter binding, while MySQL uses '%s'.
        # We need to replace '%s' with '?' to ensure your existing tools work without modification.
        sqlite_query = query.replace('%s', '?')
        
        cursor.execute(sqlite_query, params or ())
        # Convert the sqlite3.Row objects into standard Python dictionaries
        results = [dict(row) for row in cursor.fetchall()]
        
        return results
    except sqlite3.Error as error:
        print("SQLite execution failed. Error:", error)
        return None
    finally:
        if 'cursor' in locals() and cursor is not None:
            cursor.close()
        if 'conn' in locals() and conn is not None:
            conn.close()