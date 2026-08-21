import time
import redis
import os
import psycopg2

def test_redis():
    try:
        r = redis.Redis(
            host=os.getenv('REDIS_HOST', 'redis'),
            port=int(os.getenv('REDIS_PORT', 6379)),
            db=int(os.getenv('REDIS_DB', 0)),
            decode_responses=True
        )
        if r.ping():
            print("✅ Redis connecté avec succès !")
            return True
    except Exception as e:
        print(f"❌ Erreur Redis : {e}")
        return False

def test_postgres():
    try:
        conn = psycopg2.connect(
            host=os.getenv('POSTGRES_HOST', 'postgres'),
            port=os.getenv('POSTGRES_PORT', 5432),
            user=os.getenv('POSTGRES_USER', 'crawler'),
            password=os.getenv('POSTGRES_PASSWORD', 'supersecret'),
            database=os.getenv('POSTGRES_DB', 'yennenga')
        )
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.close()
        conn.close()
        print("✅ Postgres connecté avec succès !")
        return True
    except Exception as e:
        print(f"❌ Erreur Postgres : {e}")
        return False

if __name__ == "__main__":
    print("🕷️ Yennenga Spider – POC en cours de démarrage...")
    
    # Attendre que les services soient prêts
    time.sleep(5)
    
    redis_ok = test_redis()
    postgres_ok = test_postgres()
    
    if redis_ok and postgres_ok:
        print("✅ Tous les services sont connectés !")
        print("🔁 En attente d'instructions... (Ctrl+C pour arrêter)")
        while True:
            time.sleep(10)  # Boucle d'attente pour le POC
    else:
        print("❌ Un ou plusieurs services ne sont pas accessibles.")
        exit(1)