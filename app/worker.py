import os
import time
import sys
import socket
import psutil
from logger import logger
from config import Config
from models import Database
from redis_client import RedisClient
from crawler import YennengaCrawler
from stats import stats

class Worker:
    def __init__(self, worker_id):
        self.worker_id = worker_id
        self.worker_name = f"Yennenga-Worker-{worker_id}"
        self.redis_client = None
        self.db = None
        self.crawler = None

    def connect(self):
        self.redis_client = RedisClient()
        if not self.redis_client.connect():
            logger.error(f"{self.worker_name} : Impossible de se connecter à Redis")
            return False

        self.db = Database()
        if not self.db.connect():
            logger.error(f"{self.worker_name} : Impossible de se connecter à Postgres")
            return False

        if not self.db.init_tables():
            logger.error(f"{self.worker_name} : Impossible d'initialiser les tables")
            return False

        self.crawler = YennengaCrawler(self.db, self.redis_client)
        return True

    def run(self):
        logger.info(f"🕷️ {self.worker_name} – Démarrage")

        if not self.connect():
            return

        logger.info(f"✅ {self.worker_name} connecté et prêt !")

        try:
            while True:
                url = None
                attempt = 1
                if psutil.virtual_memory().percent > 85:
                    logger.warning(f"{self.worker_name} : RAM système à {psutil.virtual_memory().percent}%")

                # 1. Vérifier d'abord la file différée
                delayed_url, delayed_attempt = self.redis_client.pop_retry_delayed()
                if delayed_url:
                    url = delayed_url
                    attempt = delayed_attempt
                    logger.info(f"{self.worker_name} 🔁 Réessai différé : {url}")
                else:
                    # 2. Vérifier la file retry classique
                    retry_url, retry_attempt = self.redis_client.pop_retry_url()
                    if retry_url:
                        url = retry_url
                        attempt = retry_attempt
                        logger.info(f"{self.worker_name} 🔁 Réessai : {url}")
                    else:
                        # 3. Vérifier la file normale
                        url = self.redis_client.pop_url()
                        if url:
                            logger.debug(f"{self.worker_name} 🆕 Nouvelle URL : {url}")

                # Si on a une URL valide
                if url and url != 'None' and url.strip() and url.startswith(('http://', 'https://')):
                    start_time = time.time()
                    result = self.crawler.crawl_url(url, attempt)
                    response_time = time.time() - start_time

                    if result:
                        logger.info(f"{self.worker_name} 📄 {result['title'][:50]}... ({response_time:.1f}s)")
                    time.sleep(Config.CRAWL_DELAY)
                else:
                    pending = self.redis_client.get_pending_count()
                    if pending > 0:
                        logger.info(f"{self.worker_name} 💤 {pending} URLs en attente...")
                    else:
                        logger.info(f"{self.worker_name} 💤 Aucune URL. Pause 10s...")
                    time.sleep(10)

        except KeyboardInterrupt:
            logger.info(f"{self.worker_name} 🛑 Arrêt demandé")
        except Exception as e:
            logger.error(f"{self.worker_name} ❌ Erreur : {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.redis_client.close()
            self.db.close()
            logger.info(f"{self.worker_name} 👋 Arrêt")

def main():
    # Générer un ID unique basé sur hostname + PID (évite les doublons en scale)
    env_id = os.getenv('WORKER_ID')
    if env_id:
        worker_id = env_id
    else:
        worker_id = f"{socket.gethostname()}-{os.getpid()}"

    worker = Worker(worker_id)
    worker.run()

if __name__ == "__main__":
    main()