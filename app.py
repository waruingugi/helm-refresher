import os
from flask import Flask, jsonify
import redis
import psycopg2

app = Flask(__name__)
VERSION = os.environ.get("APP_VERSION", "1.0")
WELCOME = os.environ.get("WELCOME_MESSAGE", "Hello from Flask")

def redis_client():
    return redis.Redis(host=os.environ.get("REDIS_HOST", "redis"), port=6379, decode_responses=True)

def db_conn():
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "postgres"),
        dbname=os.environ.get("POSTGRES_DB", "appdb"),
        user=os.environ.get("POSTGRES_USER", "appuser"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
    )

@app.route("/")
def index():
    hits = redis_client().incr("hits")
    conn = db_conn()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS visits (id SERIAL PRIMARY KEY)")
    cur.execute("INSERT INTO visits DEFAULT VALUES")
    cur.execute("SELECT count(*) FROM visits")
    visits = cur.fetchone()[0]
    conn.commit(); cur.close(); conn.close()
    return jsonify(message=WELCOME, version=VERSION, redis_hits=hits, db_visits=visits)

@app.route("/healthz")
def healthz():
    return jsonify(status="ok")

@app.route("/version")
def version():
    return jsonify(version=VERSION)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)