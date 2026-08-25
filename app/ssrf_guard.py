import socket
import ipaddress
from urllib.parse import urlparse
from logger import logger

class SSRFGuard:
    """Protection contre Server-Side Request Forgery (SSRF).

    Bloque les URLs qui pointent vers des réseaux privés,
    localhost, ou endpoints sensibles (metadata cloud).

    Plages bloquées :
        - localhost (toutes formes)
        - 127.0.0.0/8 (loopback)
        - 10.0.0.0/8 (RFC1918)
        - 172.16.0.0/12 (RFC1918)
        - 192.168.0.0/16 (RFC1918)
        - 169.254.0.0/16 (link-local)
        - 0.0.0.0/8 (current network)
        - ::1 (IPv6 loopback)
        - fc00::/7 (IPv6 unique local)
        - fe80::/10 (IPv6 link-local)

    Endpoints metadata bloqués :
        - 169.254.169.254 (AWS, GCP, Azure, DigitalOcean...)
    """

    # Réseaux privés IPv4
    BLOCKED_NETWORKS_V4 = [
        ipaddress.ip_network("127.0.0.0/8"),      # Loopback
        ipaddress.ip_network("10.0.0.0/8"),       # RFC1918
        ipaddress.ip_network("172.16.0.0/12"),    # RFC1918
        ipaddress.ip_network("192.168.0.0/16"),   # RFC1918
        ipaddress.ip_network("169.254.0.0/16"),   # Link-local
        ipaddress.ip_network("0.0.0.0/8"),        # Current network
        ipaddress.ip_network("100.64.0.0/10"),    # Carrier-grade NAT
        ipaddress.ip_network("192.0.0.0/24"),     # IETF Protocol Assignments
        ipaddress.ip_network("192.0.2.0/24"),     # TEST-NET-1
        ipaddress.ip_network("198.18.0.0/15"),    # Benchmark testing
        ipaddress.ip_network("198.51.100.0/24"),  # TEST-NET-2
        ipaddress.ip_network("203.0.113.0/24"),   # TEST-NET-3
        ipaddress.ip_network("224.0.0.0/4"),      # Multicast
        ipaddress.ip_network("240.0.0.0/4"),      # Reserved
        ipaddress.ip_network("255.255.255.255/32"), # Broadcast
    ]

    # Réseaux privés IPv6
    BLOCKED_NETWORKS_V6 = [
        ipaddress.ip_network("::1/128"),          # Loopback
        ipaddress.ip_network("fc00::/7"),         # Unique local
        ipaddress.ip_network("fe80::/10"),        # Link-local
        ipaddress.ip_network("::ffff:0:0/96"),    # IPv4-mapped
    ]

    # Hostnames bloqués (sans résolution DNS)
    BLOCKED_HOSTNAMES = [
        'localhost',
        'localhost.localdomain',
        'ip6-localhost',
        'ip6-loopback',
    ]

    # Endpoints metadata cloud (toujours bloqués)
    METADATA_ENDPOINTS = [
        '169.254.169.254',  # AWS, GCP, Azure, DO, Alibaba, Hetzner...
    ]

    def __init__(self):
        self.blocked_reason = None

    def is_safe(self, url):
        """Vérifier si une URL est sûre (pas de SSRF).

        Retourne True si l'URL est autorisée, False sinon.
        Met à jour self.blocked_reason avec la raison du blocage.
        """
        self.blocked_reason = None

        if not url:
            self.blocked_reason = "URL vide"
            return False

        parsed = urlparse(url)
        hostname = parsed.hostname

        if not hostname:
            self.blocked_reason = "Hostname manquant"
            return False

        hostname_lower = hostname.lower()

        # 1. Vérifier les hostnames bloqués (sans DNS)
        if hostname_lower in self.BLOCKED_HOSTNAMES:
            self.blocked_reason = f"Hostname bloqué : {hostname}"
            return False

        # 2. Vérifier si c'est une IP directe
        try:
            ip = ipaddress.ip_address(hostname)
            return self._check_ip(ip, hostname)
        except ValueError:
            # C'est un hostname, on résout le DNS
            pass

        # 3. Résolution DNS
        try:
            resolved_ips = socket.getaddrinfo(hostname, None)
            for family, _, _, _, sockaddr in resolved_ips:
                ip_str = sockaddr[0]
                try:
                    ip = ipaddress.ip_address(ip_str)
                    if not self._check_ip(ip, hostname):
                        return False
                except ValueError:
                    continue
        except socket.gaierror as e:
            self.blocked_reason = f"DNS non résolvable : {hostname} ({e})"
            return False
        except Exception as e:
            self.blocked_reason = f"Erreur DNS : {hostname} ({e})"
            return False

        return True

    def _check_ip(self, ip, hostname):
        """Vérifier si une IP est dans une plage bloquée."""
        ip_str = str(ip)

        # Vérifier les endpoints metadata
        if ip_str in self.METADATA_ENDPOINTS:
            self.blocked_reason = f"Endpoint metadata cloud bloqué : {ip_str}"
            return False

        # Vérifier les réseaux IPv4
        if isinstance(ip, ipaddress.IPv4Address):
            for network in self.BLOCKED_NETWORKS_V4:
                if ip in network:
                    self.blocked_reason = f"IP privée bloquée : {ip_str} (réseau {network})"
                    return False

        # Vérifier les réseaux IPv6
        if isinstance(ip, ipaddress.IPv6Address):
            for network in self.BLOCKED_NETWORKS_V6:
                if ip in network:
                    self.blocked_reason = f"IP privée bloquée : {ip_str} (réseau {network})"
                    return False

        return True

    def get_reason(self):
        """Retourner la raison du dernier blocage."""
        return self.blocked_reason