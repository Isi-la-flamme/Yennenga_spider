import time
from collections import defaultdict
from logger import logger

class CrawlerStats:
    """Statistiques en temps réel du crawler"""
    
    def __init__(self):
        self.start_time = time.time()
        self.pages_crawled = 0
        self.links_found = 0
        self.links_added = 0
        self.errors = 0
        self.timeouts = 0
        self.redirects = 0
        self.filtered_urls = 0
        self.already_visited = 0
        self.domain_stats = defaultdict(int)
        self.domain_errors = defaultdict(int)
        self.response_times = []
        self.last_report_time = time.time()
    
    def page_crawled(self, domain, response_time):
        """Enregistrer une page crawlé"""
        self.pages_crawled += 1
        self.domain_stats[domain] += 1
        self.response_times.append(response_time)
        
        # Log toutes les 50 pages
        if self.pages_crawled % 50 == 0:
            self.print_report()
    
    def link_found(self, count=1):
        self.links_found += count
    
    def link_added(self, count=1):
        self.links_added += count
    
    def error(self, domain, error_type):
        self.errors += 1
        self.domain_errors[domain] += 1
        if error_type == 'timeout':
            self.timeouts += 1
    
    def redirect(self):
        self.redirects += 1
    
    def filtered(self):
        self.filtered_urls += 1
    
    def visited(self):
        self.already_visited += 1
    
    def get_report(self):
        """Générer un rapport des statistiques"""
        elapsed = time.time() - self.start_time
        avg_response = sum(self.response_times) / len(self.response_times) if self.response_times else 0
        
        # Calculer le taux de crawl
        pages_per_minute = self.pages_crawled / (elapsed / 60) if elapsed > 0 else 0
        
        return {
            'uptime': f"{int(elapsed // 3600)}h {int((elapsed % 3600) // 60)}m {int(elapsed % 60)}s",
            'pages_crawled': self.pages_crawled,
            'links_found': self.links_found,
            'links_added': self.links_added,
            'already_visited': self.already_visited,
            'errors': self.errors,
            'timeouts': self.timeouts,
            'redirects': self.redirects,
            'filtered': self.filtered_urls,
            'avg_response_ms': round(avg_response * 1000, 2),
            'pages_per_minute': round(pages_per_minute, 2),
            'domains': dict(self.domain_stats),
            'domain_errors': dict(self.domain_errors)
        }
    
    def print_report(self):
        """Afficher un rapport dans les logs"""
        report = self.get_report()
        logger.info("=" * 60)
        logger.info("📊 RAPPORT DE CRAWL")
        logger.info("=" * 60)
        logger.info(f"⏱️  Uptime: {report['uptime']}")
        logger.info(f"📄 Pages: {report['pages_crawled']} ({report['pages_per_minute']}/min)")
        logger.info(f"🔗 Liens trouvés: {report['links_found']}")
        logger.info(f"➕ Liens ajoutés: {report['links_added']}")
        logger.info(f"♻️  Déjà visités: {report['already_visited']}")
        logger.info(f"⏰ Timeouts: {report['timeouts']}")
        logger.info(f"❌ Erreurs: {report['errors']}")
        logger.info(f"🔄 Redirections: {report['redirects']}")
        logger.info(f"⏱️  Temps moyen: {report['avg_response_ms']}ms")
        logger.info("-" * 60)
        logger.info("📈 Top 5 domaines:")
        for domain, count in sorted(report['domains'].items(), key=lambda x: x[1], reverse=True)[:5]:
            logger.info(f"   - {domain}: {count} pages")
        logger.info("=" * 60)

# Instance globale
stats = CrawlerStats()