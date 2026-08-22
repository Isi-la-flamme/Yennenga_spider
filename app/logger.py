import logging
import sys
import os
from datetime import datetime

class Logger:
    """Gestionnaire de logs pour Yennenga Spider"""
    
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance
    
    def _initialize(self):
        self.logger = logging.getLogger('yennenga')
        self.logger.setLevel(logging.DEBUG)
        
        # Format des logs
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        # Handler console
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        # Handler fichier - avec création automatique du dossier
        try:
            # 🆕 Créer le dossier logs si nécessaire
            log_dir = 'logs'
            if not os.path.exists(log_dir):
                os.makedirs(log_dir)
                print(f"📁 Dossier {log_dir} créé")
            
            log_file = os.path.join(log_dir, 'yennenga.log')
            file_handler = logging.FileHandler(log_file)
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(formatter)
            self.logger.addHandler(file_handler)
            print(f"📝 Logs écrits dans {log_file}")
            
        except Exception as e:
            self.logger.warning(f"Impossible d'écrire dans le fichier de logs : {e}")
    
    def info(self, msg):
        self.logger.info(msg)
    
    def debug(self, msg):
        self.logger.debug(msg)
    
    def warning(self, msg):
        self.logger.warning(msg)
    
    def error(self, msg):
        self.logger.error(msg)
    
    def critical(self, msg):
        self.logger.critical(msg)

# Instance globale
logger = Logger()