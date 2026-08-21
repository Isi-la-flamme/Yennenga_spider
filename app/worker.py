import time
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
    print(f"   - Max retries: {Config.MAX_RETRIES}")
    
    db = Database()
    if not db.connect():
        print("❌ Impossible de se connecter à Postgres")
        return
    
    if not db.init_tables():
        print("❌ Impossible d'initialiser les tables")
        db.close()
        return
    
    redis_client = RedisClient()
    if not redis_client.connect():
        print("❌ Impossible de se connecter à Redis")
        db.close()
        return
    
    redis_client.clear_queues()
    crawler = YennengaCrawler(db, redis_client)
    
    print("✅ Tous les services sont connectés !")
    print("🕸️ Yennenga Spider est prête à tisser sa toile...")
    
    test_urls = [
        "https://www.gouvernement.gov.bf",
        "https://www.primature.gov.bf",
        "https://www.assembleenationale.bf"
    ]
    
    print("📌 Ajout des URLs de test :")
    for url in test_urls:
        print(f"   - {url}")
        redis_client.push_url(url, 'high')
    
    print(f"📊 {redis_client.get_pending_count()} URLs en attente\n")
    
    try:
        while True:
            url = None
            attempt = 1
            
            # 1. Vérifier la file retry
            retry_url, retry_attempt = redis_client.pop_retry_url()
            if retry_url:
                url = retry_url
                attempt = retry_attempt
                print(f"🔁 Récupération d'une URL en réessai : {url}")
            else:
                # 2. Vérifier la file normale
                url = redis_client.pop_url()
                if url:
                    print(f"🆕 Récupération d'une nouvelle URL : {url}")
                else:
                    # Aucune URL disponible
                    pending = redis_client.get_pending_count()
                    if pending > 0:
                        print(f"💤 {pending} URLs en attente...")
                    else:
                        print("💤 Aucune URL en file d'attente. Pause de 10s...")
                    time.sleep(10)
                    continue  # ← CRUCIAL : revenir en début de boucle
            
            # Si on a une URL valide
            if url and url != 'None' and url.strip() and url.startswith(('http://', 'https://')):
                result = crawler.crawl_url(url, attempt)
                if result:
                    print(f"   📄 {result['title'][:50]}...")
                time.sleep(Config.CRAWL_DELAY)
            else:
                print(f"⚠️ URL invalide ignorée : {url}")
                time.sleep(2)
                
    except KeyboardInterrupt:
        print("\n🛑 Arrêt demandé par l'utilisateur")
    except Exception as e:
        print(f"\n❌ Erreur inattendue : {e}")
        import traceback
        traceback.print_exc()
    finally:
        stats = crawler.get_stats()
        print("\n📊 Statistiques finales :")
        print(f"   - Pages crawlé : {stats['total_pages_crawled']}")
        print(f"   - Liens trouvés : {stats['total_links_found']}")
        print(f"   - Erreurs : {stats['total_errors']}")
        
        redis_client.close()
        db.close()
        print("👋 Yennenga Spider s'endort...")

if __name__ == "__main__":
    main()