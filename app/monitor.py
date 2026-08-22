#!/usr/bin/env python3
import os
import time
import json
import subprocess
import psutil
import redis
import psycopg2
from datetime import datetime
from logger import logger

class RAMMonitor:
    """Moniteur de RAM pour Yennenga Spider"""
    
    def __init__(self):
        self.alert_threshold = 75  # Pourcentage d'alerte (75%)
        self.critical_threshold = 85  # Pourcentage critique (85%)
        self.alerted_containers = set()
        self.redis_client = None
        self.db_conn = None
        
    def connect(self):
        """Connexion à Redis et Postgres pour enregistrer les alertes"""
        try:
            self.redis_client = redis.Redis(
                host=os.getenv('REDIS_HOST', 'localhost'),
                port=int(os.getenv('REDIS_PORT', 6379)),
                db=int(os.getenv('REDIS_DB', 0)),
                decode_responses=True
            )
            self.redis_client.ping()
        except:
            self.redis_client = None
        
        try:
            self.db_conn = psycopg2.connect(
                host=os.getenv('POSTGRES_HOST', 'localhost'),
                port=os.getenv('POSTGRES_PORT', 5432),
                user=os.getenv('POSTGRES_USER', 'crawler'),
                password=os.getenv('POSTGRES_PASSWORD', 'supersecret'),
                database=os.getenv('POSTGRES_DB', 'yennenga')
            )
        except:
            self.db_conn = None
    
    def get_worker_stats(self):
        """Récupérer les stats des workers Docker"""
        workers = []
        
        try:
            # Récupérer tous les conteneurs Docker
            result = subprocess.run(
                ['docker', 'ps', '--format', '{{.Names}}|{{.Status}}'],
                capture_output=True,
                text=True
            )
            
            for line in result.stdout.strip().split('\n'):
                if not line:
                    continue
                
                parts = line.split('|')
                if len(parts) < 2:
                    continue
                
                name = parts[0]
                status = parts[1]
                
                # Ne garder que les workers Yennenga
                if 'worker' not in name.lower() or 'yennenga' not in name.lower():
                    continue
                
                # Récupérer la RAM via docker stats
                stats_result = subprocess.run(
                    ['docker', 'stats', name, '--no-stream', '--format', '{{.MemUsage}}'],
                    capture_output=True,
                    text=True
                )
                
                mem_usage = stats_result.stdout.strip()
                
                # Parser la RAM (ex: "54.32MiB / 512MiB")
                mem_percent = 0
                mem_used = 0
                mem_limit = 0
                
                if '/' in mem_usage:
                    parts = mem_usage.split('/')
                    if len(parts) == 2:
                        used_str = parts[0].strip()
                        limit_str = parts[1].strip()
                        
                        # Extraire les valeurs numériques
                        used_num = self._parse_memory(used_str)
                        limit_num = self._parse_memory(limit_str)
                        
                        if limit_num > 0:
                            mem_percent = (used_num / limit_num) * 100
                            mem_used = used_num
                            mem_limit = limit_num
                
                workers.append({
                    'name': name,
                    'status': status,
                    'mem_used_mb': round(mem_used / (1024 * 1024), 2),
                    'mem_limit_mb': round(mem_limit / (1024 * 1024), 2),
                    'mem_percent': round(mem_percent, 2)
                })
                
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des stats : {e}")
        
        return workers
    
    def _parse_memory(self, mem_str):
        """Parser une chaîne de mémoire (ex: 54.32MiB)"""
        try:
            if 'MiB' in mem_str:
                return float(mem_str.replace('MiB', '').strip()) * 1024 * 1024
            elif 'GiB' in mem_str:
                return float(mem_str.replace('GiB', '').strip()) * 1024 * 1024 * 1024
            elif 'MB' in mem_str:
                return float(mem_str.replace('MB', '').strip()) * 1024 * 1024
            elif 'GB' in mem_str:
                return float(mem_str.replace('GB', '').strip()) * 1024 * 1024 * 1024
            elif 'KiB' in mem_str:
                return float(mem_str.replace('KiB', '').strip()) * 1024
            else:
                return 0
        except:
            return 0
    
    def check_and_alert(self):
        """Vérifier les workers et envoyer des alertes"""
        workers = self.get_worker_stats()
        
        if not workers:
            logger.warning("Aucun worker trouvé")
            return
        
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
            
            elif mem < 20 and worker['name'] in self.alerted_containers:
                logger.info(f"✅ {name} est revenu à {mem}% (ok)")
                self.alerted_containers.discard(worker['name'])
        
        # Sauvegarder le rapport dans Redis
        if self.redis_client:
            self.redis_client.set('monitor:latest', json.dumps(report))
            self.redis_client.lpush('monitor:history', json.dumps(report))
            self.redis_client.ltrim('monitor:history', 0, 99)  # Garder les 100 derniers
        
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
            logger.error(f"Erreur lors de la sauvegarde de l'alerte : {e}")
    
    def _send_notification(self, message):
        """Envoyer une notification (console/log uniquement pour l'instant)"""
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
                    # Afficher un résumé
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