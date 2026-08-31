import os
import time
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.exc import OperationalError

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres_secure_password_123!@localhost:5432/url_shortener")

# Retry connection logic for Docker Compose startup sequence robustness
engine = None
for i in range(10):
    try:
        engine = create_engine(DATABASE_URL)
        # Test connection
        with engine.connect() as conn:
            break
    except OperationalError as e:
        if i == 9:
            raise e
        print(f"PostgreSQL not ready yet, retrying in 2 seconds... ({i+1}/10)")
        time.sleep(2)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
