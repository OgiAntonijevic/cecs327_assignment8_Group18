import os
import psycopg
from dotenv import load_dotenv

# Load database credentials from .env
load_dotenv()


# Connect to House A (Ognjen's database)
def get_connection():
    database_url = os.getenv("NEON_DATABASE_URL")

    if not database_url:
        raise ValueError("NEON_DATABASE_URL is missing from .env")

    return psycopg.connect(database_url, connect_timeout=10)


# Connect to House B (Eduardo's database)
def get_peer_connection():
    database_url = os.getenv("PEER_NEON_DATABASE_URL")

    if not database_url:
        raise ValueError("PEER_NEON_DATABASE_URL is missing from .env")

    return psycopg.connect(database_url, connect_timeout=10)


# Test both database connections
if __name__ == "__main__":
    databases = [
        ("House A (Ognjen)", get_connection),
        ("House B (Eduardo)", get_peer_connection),
    ]

    for house, connect in databases:
        print(f"\n{house}")

        try:
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT topic, COUNT(*) AS total_records
                        FROM public.sensor_data_virtual
                        GROUP BY topic
                        ORDER BY topic;
                    """)

                    for topic, count in cur.fetchall():
                        print(f"{topic}: {count} records")

        except Exception as error:
            print(f"Connection failed: {error}")
