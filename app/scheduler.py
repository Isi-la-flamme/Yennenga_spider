import os
import time
import sys
from config import Config
from models import Database
from redis_client import RedisClient
from logger import logger
from stats import stats

class Scheduler:
    """Producteur : Génère les URLs à crawler"""
    
    def __init__(self):
        self.redis_client = None
        self.db = None
    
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
        
        return True
    
    def add_seed_urls(self):
        """Ajouter les URLs initiales"""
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
            self.redis_client.push_url(url, 'high')
            logger.info(f"   📌 {url}")
        
        logger.info(f"📊 {self.redis_client.get_pending_count()} URLs en attente")
        return True
    
    def add_discovered_urls(self):
        """Ajouter périodiquement des URLs découvertes depuis la base"""
        # Cette méthode pourrait être appelée régulièrement pour
        # réinjecter des URLs découvertes mais non encore crawlées
        pass
    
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
                # Toutes les 5 minutes, vérifier s'il faut ajouter des URLs
                # (ex: depuis la base de données)
                # Pour l'instant, on attend juste
                time.sleep(300)  # 5 minutes
                
                # Afficher un petit statut
                pending = self.redis_client.get_pending_count()
                visited = self.redis_client.client.scard('urls:visited')
                logger.info(f"📊 En attente: {pending} | Visités: {visited}")
                
        except KeyboardInterrupt:
            logger.info("🛑 Arrêt demandé par l'utilisateur")
        finally:
            self.redis_client.close()
            self.db.close()
            logger.info("👋 Scheduler arrêté")

if __name__ == "__main__":
    scheduler = Scheduler()
    scheduler.run()