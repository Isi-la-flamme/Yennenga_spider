import requests
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse
from logger import logger

class SitemapParser:
    """Parser de sitemap.xml pour découvrir toutes les URLs d'un site"""
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Yennenga-Spider/1.0 (+https://github.com/yennenga-spider)'
        })
    
    def find_sitemap(self, base_url):
        """Trouver le sitemap d'un site"""
        # Chemins possibles
        sitemap_paths = [
            '/sitemap.xml',
            '/sitemap_index.xml',
            '/sitemap/sitemap.xml',
            '/sitemap/sitemap_index.xml',
            '/sitemap.xml.gz'
        ]
        
        parsed = urlparse(base_url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        
        for path in sitemap_paths:
            url = urljoin(base, path)
            try:
                response = self.session.get(url, timeout=10, allow_redirects=True)
                if response.status_code == 200:
                    content_type = response.headers.get('content-type', '')
                    if 'xml' in content_type or url.endswith('.xml'):
                        logger.info(f"🗺️ Sitemap trouvé : {url}")
                        return url
            except:
                continue
        
        return None
    
    def parse_sitemap(self, sitemap_url):
        """Parser un sitemap et extraire toutes les URLs"""
        urls = []
        
        try:
            response = self.session.get(sitemap_url, timeout=30)
            if response.status_code != 200:
                return urls
            
            # Parser le XML
            root = ET.fromstring(response.content)
            
            # Namespace du sitemap
            ns = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
            
            # URLs du sitemap
            for url_elem in root.findall('ns:url', ns):
                loc = url_elem.find('ns:loc', ns)
                if loc is not None and loc.text:
                    urls.append(loc.text)
            
            # Si c'est un sitemap index, parser les sous-sitemaps
            sitemap_elements = root.findall('ns:sitemap', ns)
            if sitemap_elements:
                for sitemap in sitemap_elements:
                    loc = sitemap.find('ns:loc', ns)
                    if loc is not None and loc.text:
                        urls.extend(self.parse_sitemap(loc.text))
            
            logger.info(f"🗺️ {len(urls)} URLs extraites du sitemap")
            
        except Exception as e:
            logger.error(f"Erreur lors du parsing du sitemap : {e}")
        
        return urls