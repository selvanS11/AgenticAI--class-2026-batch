# Reset database - WARNING: This deletes all data from tables
import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

print("Clearing all data from PostgreSQL tables...")

# Create a fresh connection
db_url = os.getenv('DATABASE_URL', 'sqlite:///./jobapp.db')
engine = create_engine(db_url)

try:
    with engine.connect() as conn:
        # Use TRUNCATE to completely clear tables (faster and resets sequences)
        print("Truncating applied_jobs table...")
        conn.execute(text("TRUNCATE TABLE applied_jobs CASCADE"))
        conn.commit()
        
        print("Truncating users table...")
        conn.execute(text("TRUNCATE TABLE users CASCADE"))
        conn.commit()
        
        print("All data deleted successfully!")
        
        # Verify tables are empty
        result = conn.execute(text("SELECT COUNT(*) FROM users"))
        user_count = result.scalar()
        
        result = conn.execute(text("SELECT COUNT(*) FROM applied_jobs"))
        job_count = result.scalar()
        
        print(f"\nVerification:")
        print(f"Users in database: {user_count}")
        print(f"Applied jobs in database: {job_count}")
        
        if user_count == 0 and job_count == 0:
            print("\nDatabase cleared successfully! All tables are empty.")
            print("You can now register a new account.")
        else:
            print(f"\nWARNING: Some data still exists!")
            
except Exception as e:
    print(f"Error: {e}")
    print("\nTrying alternative method...")
    try:
        with engine.connect() as conn:
            conn.execute(text("DELETE FROM applied_jobs"))
            conn.commit()
            conn.execute(text("DELETE FROM users"))
            conn.commit()
            print("Data cleared using DELETE method.")
    except Exception as e2:
        print(f"Alternative method also failed: {e2}")
finally:
    engine.dispose()
    print("\nDone! Now restart your Streamlit app.")
