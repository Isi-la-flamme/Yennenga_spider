import time
import sys
from config import Config
from models import Database
from redis_client import RedisClient
from crawler import YennengaCrawler
from logger import logger
from stats import stats
from sitemap import SitemapParser
from robots import RobotsParser

def main():
    logger.info("🕷️ Yennenga Spider – Le crawler légendaire")
    logger.info(f"📋 Configuration :")
    logger.info(f"   - Delay: {Config.CRAWL_DELAY}s")
    logger.info(f"   - Timeout: {Config.REQUEST_TIMEOUT}s")
    logger.info(f"   - Max pages/site: {Config.MAX_PAGES_PER_SITE}")
    logger.info(f"   - Max retries: {Config.MAX_RETRIES}")
    
    # Connexion à la base de données
    db = Database()
    if not db.connect():
        logger.error("Impossible de se connecter à Postgres")
        return
    
    # Initialisation des tables
    if not db.init_tables():
        logger.error("Impossible d'initialiser les tables")
        db.close()
        return
    
    # Connexion à Redis
    redis_client = RedisClient()
    if not redis_client.connect():
        logger.error("Impossible de se connecter à Redis")
        db.close()
        return
    
    # Vider les files pour repartir proprement
    redis_client.clear_queues()
    
    # Initialiser le crawler
    crawler = YennengaCrawler(db, redis_client)
    
    logger.info("✅ Tous les services sont connectés !")
    logger.info("🕸️ Yennenga Spider est prête à tisser sa toile...")
    
    # Ajouter des URLs de test
    test_urls = [
        "https://www.gouvernement.gov.bf",
        "https://www.primature.gov.bf",
        "https://www.assembleenationale.bf"
    ]
    
    logger.info("📌 Ajout des URLs de test :")
    for url in test_urls:
        logger.info(f"   - {url}")
        redis_client.push_url(url, 'high')
    
    logger.info(f"📊 {redis_client.get_pending_count()} URLs en attente\n")
    
    try:
        while True:
            url = None
            attempt = 1
            
            # 1. Vérifier la file retry
            retry_url, retry_attempt = redis_client.pop_retry_url()
            if retry_url:
                url = retry_url
                attempt = retry_attempt
                logger.info(f"🔁 Réessai : {url} (tentative {attempt}/{Config.MAX_RETRIES})")
            else:
                # 2. Vérifier la file normale
                url = redis_client.pop_url()
                if url:
                    logger.debug(f"🆕 Nouvelle URL : {url}")
            
            # Si on a une URL valide
            if url and url != 'None' and url.strip() and url.startswith(('http://', 'https://')):
                start_time = time.time()
                result = crawler.crawl_url(url, attempt)
                response_time = time.time() - start_time
                
                if result:
                    logger.info(f"   📄 {result['title'][:50]}...")
                    stats.pages_crawled += 1
                time.sleep(Config.CRAWL_DELAY)
            else:
                # Aucune URL disponible
                pending = redis_client.get_pending_count()
                if pending > 0:
                    logger.info(f"💤 {pending} URLs en attente...")
                else:
                    logger.info("💤 Aucune URL en file d'attente. Pause de 10s...")
                    # Générer un rapport toutes les 10 minutes
                    if stats.pages_crawled > 0:
                        stats.print_report()
                time.sleep(10)
                
    except KeyboardInterrupt:
        logger.info("🛑 Arrêt demandé par l'utilisateur")
    except Exception as e:
        logger.error(f"❌ Erreur inattendue : {e}")
        import traceback
        traceback.print_exc()
    finally:
        # Rapport final
        logger.info("\n" + "=" * 60)
        logger.info("📊 RAPPORT FINAL")
        logger.info("=" * 60)
        report = stats.get_report()
        logger.info(f"⏱️  Uptime: {report['uptime']}")
        logger.info(f"📄 Pages crawlé : {report['pages_crawled']}")
        logger.info(f"🔗 Liens trouvés : {report['links_found']}")
        logger.info(f"➕ Liens ajoutés : {report['links_added']}")
        logger.info(f"❌ Erreurs : {report['errors']}")
        logger.info("=" * 60)
        
        redis_client.close()
        db.close()
        logger.info("👋 Yennenga Spider s'endort...")

if __name__ == "__main__":
    main()