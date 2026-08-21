import time
from config import Config
from models import Database
from redis_client import RedisClient

def main():
    print("🕷️ Yennenga Spider – POC en cours de démarrage...")
    print(f"📋 Configuration :")
    print(f"   - Delay: {Config.CRAWL_DELAY}s")
    print(f"   - Max retries: {Config.MAX_RETRIES}")
    print(f"   - Timeout: {Config.TIMEOUT}s")
    
    # Connexion à la base de données
    db = Database()
    if not db.connect():
        print("❌ Impossible de se connecter à Postgres")
        return
    
    # Initialisation des tables
    if not db.init_tables():
        print("❌ Impossible d'initialiser les tables")
        db.close()
        return
    
    # Connexion à Redis
    redis_client = RedisClient()
    if not redis_client.connect():
        print("❌ Impossible de se connecter à Redis")
        db.close()
        return
    
    print("✅ Tous les services sont connectés !")
    print("🔁 En attente d'instructions... (Ctrl+C pour arrêter)")
    
    try:
        while True:
            time.sleep(5)  # Boucle d'attente pour le POC
    except KeyboardInterrupt:
        print("\n🛑 Arrêt demandé par l'utilisateur")
    finally:
        redis_client.close()
        db.close()
        print("👋 Yennenga Spider s'endort...")

if __name__ == "__main__":
    main()