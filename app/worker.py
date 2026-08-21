import time
import sys
from config import Config
from models import Database
from redis_client import RedisClient
from crawler import YennengaCrawler

def main():
    print("🕷️ Yennenga Spider – Le crawler légendaire")
    print(f"📋 Configuration :")
    print(f"   - Delay: {Config.CRAWL_DELAY}s")
    print(f"   - Max retries: {Config.MAX_RETRIES}")
    print(f"   - Timeout: {Config.TIMEOUT}s")
    print(f"   - User Agent: {Config.USER_AGENT}")
    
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
    
    # Initialiser le crawler
    crawler = YennengaCrawler(db, redis_client)
    
    print("✅ Tous les services sont connectés !")
    print("🕸️ Yennenga Spider est prête à tisser sa toile...")
    
    # Ajouter une URL de test si Redis est vide
    test_url = "https://www.sig.gov.bf"  # Ou une URL de test
    if redis_client.client.llen('urls:to_crawl') == 0:
        print(f"📌 Ajout d'une URL de test : {test_url}")
        redis_client.push_url(test_url)
    
    try:
        while True:
            # Récupérer une URL
            url = redis_client.pop_url()
            
            if url:
                # Crawler l'URL
                result = crawler.crawl_url(url)
                
                if result:
                    print(f"   📄 {result['title'][:50]}...")
                
                # Petit délai pour être poli
                time.sleep(Config.CRAWL_DELAY)
            else:
                # Pas d'URL en attente
                print("💤 Pas d'URLs dans la file d'attente. Attente...")
                time.sleep(5)
                
    except KeyboardInterrupt:
        print("\n🛑 Arrêt demandé par l'utilisateur")
    finally:
        redis_client.close()
        db.close()
        print("👋 Yennenga Spider s'endort...")

if __name__ == "__main__":
    main()