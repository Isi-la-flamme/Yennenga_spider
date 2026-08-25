import os
import time
import sys
from config import Config
from models import Database
from redis_client import RedisClient
from job_manager import JobManager
from logger import logger
from stats import stats

class Scheduler:
    """Producteur : Génère les URLs à crawler avec gestion des jobs."""

    def __init__(self):
        self.redis_client = None
        self.db = None
        self.job_manager = None

    def connect(self):
        """Établir les connexions"""
        # Redis
        self.redis_client = RedisClient()
        if not self.redis_client.connect():
            logger.error("Impossible de se connecter à Redis")
            return False

        # Postgres
        self.db = Database()
        if not self.db.connect():
            logger.error("Impossible de se connecter à Postgres")
            return False

        # Initialiser les tables
        if not self.db.init_tables():
            logger.error("Impossible d'initialiser les tables")
            return False

        # Job Manager
        self.job_manager = JobManager(self.redis_client)

        return True

    def add_seed_urls(self):
        """Ajouter les URLs initiales (graines) avec création de jobs."""
        logger.info("🌱 Ajout des URLs initiales (graines)")

        # URLs de départ
        seed_urls = [
            # Sites gouvernementaux
            "https://www.gouvernement.gov.bf",
            "https://www.primature.gov.bf",
            "https://www.assembleenationale.bf",
            "https://www.sig.gov.bf",

            # Autres sites institutionnels
            "https://www.cour-constitutionnelle.bf",
            "https://www.cese.bf",

            # Médias
            "https://www.lefaso.net",
            "https://www.sidwaya.bf",

            # Éducation
            "https://www.univ-ouaga.bf",
            "https://www.univ-bobo.bf",
        ]

        for url in seed_urls:
            # 🔴 TICKET-04 : Créer le job explicitement
            job = self.job_manager.create_job(url, priority='high')
            if job['state'] == 'QUEUED':
                self.redis_client.push_url(url, 'high')
                logger.info(f"   📋 Job {job['id']} créé | 📌 {url}")
            else:
                logger.debug(f"   ⏭️ Job {job['id']} déjà existant ({job['state']})")

        logger.info(f"📊 {self.redis_client.get_pending_count()} URLs en attente")
        return True

    def show_stats(self):
        """Afficher les statistiques du système de jobs."""
        stats = self.job_manager.get_stats()
        logger.info("=" * 60)
        logger.info("📊 STATS JOBS")
        logger.info("=" * 60)
        logger.info(f"   Total jobs : {stats.get('total_jobs', 0)}")
        logger.info(f"   En cours : {stats.get('processing', 0)}")
        logger.info(f"   DLQ : {stats.get('dead', 0)}")
        for state, count in stats.get('by_state', {}).items():
            logger.info(f"   {state} : {count}")
        logger.info("=" * 60)

    def run(self):
        """Boucle principale du scheduler"""
        logger.info("=" * 60)
        logger.info("🕷️ Yennenga Spider – Scheduler (Producteur)")
        logger.info("=" * 60)

        if not self.connect():
            return

        # Vider Redis pour repartir proprement (optionnel)
        # self.redis_client.clear_queues()

        # Ajouter les URLs initiales
        self.add_seed_urls()

        logger.info("🔄 Scheduler en attente...")
        logger.info("   (Appuyez sur Ctrl+C pour arrêter)")

        try:
            while True:
                # Toutes les 5 minutes, afficher les stats
                time.sleep(300)  # 5 minutes

                # Afficher un petit statut
                pending = self.redis_client.get_pending_count()
                visited = self.redis_client.client.scard('urls:visited')
                logger.info(f"📊 En attente: {pending} | Visités: {visited}")

                # 🔴 TICKET-04 : Afficher les stats des jobs
                self.show_stats()

        except KeyboardInterrupt:
            logger.info("🛑 Arrêt demandé par l'utilisateur")
        finally:
            self.redis_client.close()
            self.db.close()
            logger.info("👋 Scheduler arrêté")

if __name__ == "__main__":
    scheduler = Scheduler()
    scheduler.run()