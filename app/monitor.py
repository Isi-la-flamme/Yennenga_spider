import os
import time
import json
import redis
import psycopg2
import docker
from datetime import datetime
from logger import logger

class RAMMonitor:
    def __init__(self):
        self.alert_threshold = 75
        self.critical_threshold = 85
        self.alerted_containers = set()
        self.redis_client = None
        self.db_conn = None
        # Client Docker
        try:
            self.docker_client = docker.from_env()
            logger.info("✅ Connexion à l'API Docker établie")
        except Exception as e:
            logger.error(f"❌ Impossible de se connecter à l'API Docker : {e}")
            self.docker_client = None
    
    def connect(self):
        """Connexion à Redis et Postgres"""
        try:
            self.redis_client = redis.Redis(
                host=os.getenv('REDIS_HOST', 'localhost'),
                port=int(os.getenv('REDIS_PORT', 6379)),
                db=int(os.getenv('REDIS_DB', 0)),
                decode_responses=True
            )
            self.redis_client.ping()
            logger.info("✅ Connexion Redis établie")
        except Exception as e:
            logger.error(f"Redis : {e}")
            self.redis_client = None
        
        try:
            self.db_conn = psycopg2.connect(
                host=os.getenv('POSTGRES_HOST', 'localhost'),
                port=os.getenv('POSTGRES_PORT', 5432),
                user=os.getenv('POSTGRES_USER', 'crawler'),
                password=os.getenv('POSTGRES_PASSWORD', 'supersecret'),
                database=os.getenv('POSTGRES_DB', 'yennenga')
            )
            logger.info("✅ Connexion Postgres établie")
        except Exception as e:
            logger.error(f"Postgres : {e}")
            self.db_conn = None
    
    def get_worker_stats(self):
        """Récupérer les stats des workers via l'API Docker"""
        workers = []
        
        if not self.docker_client:
            logger.warning("Client Docker non disponible")
            return workers
        
        try:
            containers = self.docker_client.containers.list()
            
            for container in containers:
                name = container.name
                
                # Ne garder que les workers Yennenga
                if 'worker' not in name.lower() or 'yennenga' not in name.lower():
                    continue
                
                try:
                    stats = container.stats(stream=False)
                    mem_usage = stats.get('memory_stats', {}).get('usage', 0)
                    mem_limit = stats.get('memory_stats', {}).get('limit', 1)
                    
                    if mem_limit > 0:
                        mem_percent = (mem_usage / mem_limit) * 100
                    else:
                        mem_percent = 0
                    
                    workers.append({
                        'name': name,
                        'status': container.status,
                        'mem_used_mb': round(mem_usage / (1024 * 1024), 2),
                        'mem_limit_mb': round(mem_limit / (1024 * 1024), 2),
                        'mem_percent': round(mem_percent, 2)
                    })
                    
                except Exception as e:
                    logger.debug(f"Erreur pour {name} : {e}")
                    
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des stats Docker : {e}")
        
        return workers
    
    def check_and_alert(self):
        """Vérifier les workers et envoyer des alertes"""
        workers = self.get_worker_stats()
        
        if not workers:
            logger.warning("Aucun worker trouvé")
            return None
        
        # Générer un rapport
        report = {
            'timestamp': datetime.now().isoformat(),
            'workers': workers,
            'total_workers': len(workers),
            'avg_mem_percent': round(sum(w['mem_percent'] for w in workers) / len(workers), 2)
        }
        
        # Vérifier chaque worker
        for worker in workers:
            mem = worker['mem_percent']
            name = worker['name']
            
            # Alerte si seuil dépassé
            if mem > self.critical_threshold:
                alert_msg = f"🚨 CRITIQUE : {name} à {mem}% RAM !"
                logger.critical(alert_msg)
                self._save_alert(name, mem, 'critical')
                self._send_notification(alert_msg)
                
            elif mem > self.alert_threshold:
                alert_msg = f"⚠️ ALERTE : {name} à {mem}% RAM"
                logger.warning(alert_msg)
                self._save_alert(name, mem, 'warning')
                self._send_notification(alert_msg)
            
            elif mem < 20 and name in self.alerted_containers:
                logger.info(f"✅ {name} est revenu à {mem}% (ok)")
                self.alerted_containers.discard(name)
        
        # Sauvegarder le rapport dans Redis
        if self.redis_client:
            try:
                self.redis_client.set('monitor:latest', json.dumps(report))
                self.redis_client.lpush('monitor:history', json.dumps(report))
                self.redis_client.ltrim('monitor:history', 0, 99)
            except Exception as e:
                logger.error(f"Erreur sauvegarde Redis : {e}")
        
        return report
    
    def _save_alert(self, container_name, mem_percent, level):
        """Sauvegarder une alerte dans Postgres"""
        if not self.db_conn:
            return
        
        try:
            cur = self.db_conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS alerts (
                    id SERIAL PRIMARY KEY,
                    container_name VARCHAR(100),
                    mem_percent FLOAT,
                    level VARCHAR(20),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            cur.execute("""
                INSERT INTO alerts (container_name, mem_percent, level)
                VALUES (%s, %s, %s)
            """, (container_name, mem_percent, level))
            
            self.db_conn.commit()
            cur.close()
        except Exception as e:
            logger.error(f"Erreur sauvegarde alerte : {e}")
    
    def _send_notification(self, message):
        """Envoyer une notification (console/log uniquement)"""
        logger.info(f"🔔 NOTIFICATION : {message}")
        # TODO: Ajouter Telegram, Email, Slack, etc.
    
    def run(self, interval=30):
        """Boucle principale du moniteur"""
        logger.info("=" * 60)
        logger.info("🕷️ Yennenga Spider - Moniteur RAM")
        logger.info(f"📊 Seuil d'alerte : {self.alert_threshold}%")
        logger.info(f"📊 Seuil critique : {self.critical_threshold}%")
        logger.info(f"⏱️  Intervalle : {interval}s")
        logger.info("=" * 60)
        
        self.connect()
        
        try:
            while True:
                report = self.check_and_alert()
                
                if report:
                    logger.info(f"📊 {len(report['workers'])} workers | "
                              f"RAM moyenne : {report['avg_mem_percent']}% | "
                              f"Max : {max(w['mem_percent'] for w in report['workers'])}%")
                
                time.sleep(interval)
                
        except KeyboardInterrupt:
            logger.info("🛑 Moniteur arrêté")
        except Exception as e:
            logger.error(f"❌ Erreur du moniteur : {e}")
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    monitor = RAMMonitor()
    monitor.run()