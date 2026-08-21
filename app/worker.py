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
    print(f"   - Timeout: {Config.REQUEST_TIMEOUT}s")
    print(f"   - Max pages/site: {Config.MAX_PAGES_PER_SITE}")
    print(f"   - User Agent: {Config.USER_AGENT}")
    print(f"   - Verify SSL: {Config.VERIFY_SSL}")
    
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
    
    # Ajouter des URLs de test si Redis est vide
    test_urls = [
        "https://www.sig.gov.bf",
        "https://www.primature.gov.bf",
        "https://www.gouvernement.gov.bf",
        "https://www.assembleenationale.bf"
    ]
    
    if redis_client.get_pending_count() == 0:
        for url in test_urls:
            print(f"📌 Ajout d'une URL de test : {url}")
            redis_client.push_url(url, 'high')
    
    try:
        while True:
            # D'abord les URLs à réessayer
            retry_url = redis_client.pop_retry_url()
            if retry_url:
                print(f"🔁 Réessai : {retry_url}")
                result = crawler.crawl_url(retry_url)
                if result:
                    print(f"   ✅ Réessai réussi !")
                time.sleep(Config.CRAWL_DELAY)
                continue
            
            # Puis les nouvelles URLs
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
                pending = redis_client.get_pending_count()
                if pending > 0:
                    print(f"💤 {pending} URLs en attente...")
                else:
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