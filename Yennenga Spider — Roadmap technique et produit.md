# YENNENGA SPIDER
## Roadmap technique, résilience et évolution produit

> Objectif : transformer progressivement Yennenga Spider, actuellement au stade de POC/pré-alpha, en une infrastructure fiable d'exploration, d'indexation, d'observation et à terme de préservation du Web burkinabè.

---

# 1. VISION

Yennenga Spider ne doit pas rester un simple crawler.

Le projet doit évoluer vers :

```text
                    YENNENGA
                       │
          ┌────────────┼────────────┐
          │            │            │
       EXPLORER      INDEXER     PRESERVER
          │            │            │
          └────────────┼────────────┘
                       │
                       ▼
              CORPUS WEB BURKINABÈ
                       │
          ┌────────────┼────────────┐
          │            │            │
       SEARCH      OBSERVATOIRE    API
          │            │            │
          └────────────┼────────────┘
                       │
                       ▼
                 APPLICATIONS
                       │
                       ▼
                      IA
```

Le crawler est donc le moteur de départ, pas le produit final.

---

# 2. PRIORITÉS GÉNÉRALES

L'ordre de développement doit être :

```text
1. Résilience
2. Fiabilité des données
3. Déduplication
4. Politesse / conformité du crawler
5. Tests
6. Scalabilité
7. Indexation
8. Observabilité
9. Archivage
10. API
11. Intelligence / IA
```

NE PAS inverser cet ordre.

Il est inutile d'avoir une belle interface si le crawler perd des URLs.

Il est inutile d'avoir une IA si le corpus est mauvais.

---

# 3. NIVEAU URGENT — FIABILITÉ DU CRAWLER

## URGENT-01 — Perte potentielle de jobs

### Problème

Le système actuel utilise principalement une queue Redis basée sur des listes.

Un worker peut récupérer une URL puis mourir avant d'avoir terminé son traitement.

Exemple :

```text
Redis
  │
  ▼
RPOP URL
  │
  ▼
Worker
  │
  ├── HTTP
  ├── parsing
  └── PostgreSQL
        │
        ▼
       CRASH
```

L'URL peut alors disparaître de la queue sans être terminée.

### Risque

CRITIQUE.

Une infrastructure de crawling ne doit jamais perdre silencieusement un job.

### Démarche

Mettre en place un véritable cycle de vie :

```text
QUEUED
   ↓
PROCESSING
   ↓
SUCCESS
```

ou :

```text
QUEUED
   ↓
PROCESSING
   ↓
FAIL
   ↓
RETRY
   ↓
PROCESSING
```

ou :

```text
PROCESSING
   ↓
timeout/crash
   ↓
RECOVERY
   ↓
RETRY
```

Après plusieurs échecs :

```text
FAILED
   ↓
DEAD LETTER QUEUE
```

### Architecture cible

```text
                  Redis
                    │
              crawl_jobs
                    │
              consumer group
                    │
        ┌───────────┼───────────┐
        ▼           ▼           ▼
     worker-1    worker-2    worker-N
        │           │           │
        └───────────┼───────────┘
                    │
              traitement
                    │
          ┌─────────┴─────────┐
          ▼                   ▼
        SUCCESS              FAIL
                              │
                           RETRY
                              │
                           DLQ
```

### Recommandation

Évaluer sérieusement le passage de Redis Lists à Redis Streams.

Ne pas faire cette migration avant d'avoir écrit les tests du comportement actuel.

### Tests obligatoires

```text
[ ] worker crash avant HTTP
[ ] worker crash pendant HTTP
[ ] worker crash après HTTP
[ ] worker crash avant PostgreSQL
[ ] worker crash après PostgreSQL
[ ] Redis restart
[ ] récupération des jobs PROCESSING
[ ] retry
[ ] max retries
[ ] DLQ
[ ] aucun job perdu
```

### Résultat attendu

Après un crash :

```text
jobs avant crash = 1000
jobs récupérables après crash = 1000
```

Aucune perte silencieuse.

---

# 4. URGENT-02 — Problème ACK / traitement terminé

## Problème

Le système doit pouvoir distinguer :

```text
URL retirée de la queue
```

de :

```text
URL réellement traitée
```

Ces deux événements ne sont pas équivalents.

## Démarche

Ne considérer une URL comme terminée qu'après :

```text
HTTP
 ↓
parsing
 ↓
validation
 ↓
sauvegarde
 ↓
ACK
```

Donc :

```text
ACK = traitement entièrement réussi
```

et non :

```text
ACK = worker a récupéré l'URL
```

## Test

Simuler :

```text
HTTP 200
↓
DB failure
```

Résultat attendu :

```text
pas de ACK
↓
retry
```

---

# 5. URGENT-03 — Sauvegarde PostgreSQL et erreurs

## Problème

Une erreur PostgreSQL peut actuellement être capturée alors que le crawler continue son traitement.

Risque :

```text
HTTP OK
↓
DB ERROR
↓
log erreur
↓
crawler continue
↓
URL considérée comme visitée
```

La donnée est alors potentiellement perdue.

## Démarche

Le résultat de la persistance doit être explicite :

```text
save_page()
    │
    ├── SUCCESS
    │      ↓
    │     ACK
    │
    └── FAILURE
           ↓
         RETRY
```

Une erreur de stockage doit donc remonter jusqu'au gestionnaire de job.

## Recommandation

Utiliser des transactions PostgreSQL lorsque plusieurs opérations doivent être cohérentes.

Exemple logique :

```text
BEGIN
   save page
   save metadata
   save links
COMMIT
```

Si une étape échoue :

```text
ROLLBACK
```

Puis retry du job.

## Tests

```text
[ ] DB disponible
[ ] DB indisponible
[ ] connexion perdue
[ ] INSERT échoue
[ ] UPDATE échoue
[ ] transaction rollback
[ ] transaction commit
[ ] retry après DB recovery
```

---

# 6. URGENT-04 — Déduplication

## Problème

Plusieurs workers peuvent découvrir simultanément la même URL.

Exemple :

```text
page A
 ├── X
 ├── X
 └── X
```

ou :

```text
worker 1 → X
worker 2 → X
worker 3 → X
```

## Démarche

Introduire explicitement les états :

```text
DISCOVERED
QUEUED
PROCESSING
SUCCESS
FAILED
```

et non seulement :

```text
visited / non visited
```

## Déduplication

Normaliser d'abord :

```text
HTTPS://SITE.BF/page/
https://site.bf/page
https://site.bf/page#section
```

puis produire une représentation canonique.

Ensuite :

```text
canonical_url
      ↓
hash
      ↓
deduplication
```

## Recommandation

La déduplication doit être assurée à plusieurs niveaux :

```text
1. application
2. Redis
3. PostgreSQL
```

PostgreSQL doit posséder des contraintes uniques lorsque cela est possible.

---

# 7. URGENT-05 — Priorité Redis

## Problème

Le système actuel mélange LPUSH/RPUSH avec RPOP.

La priorité annoncée n'est donc pas garantie.

## Démarche

Définir précisément le comportement attendu.

Exemple :

```text
HIGH
NORMAL
LOW
```

Puis tester :

```text
HIGH1
HIGH2
NORMAL1
NORMAL2
LOW1
```

Le système doit respecter la politique choisie.

## Recommandation

Ne pas conserver une fonctionnalité de priorité tant que son comportement n'est pas déterministe et testé.

---

# 8. URGENT-06 — Retry

## Problème

Le mécanisme de retry actuel doit être rendu atomique et sûr en concurrence.

## Démarche

Définir :

```text
attempt_count
next_attempt_at
last_error
status
```

Exemple :

```text
attempt 1 → 10 sec
attempt 2 → 30 sec
attempt 3 → 2 min
attempt 4 → 10 min
attempt 5 → DLQ
```

## Recommandation

Utiliser un exponential backoff avec jitter.

Exemple conceptuel :

```text
delay = base * 2^attempt + random_jitter
```

Éviter que 1000 jobs échoués repartent exactement au même moment.

---

# 9. URGENT-07 — Lock des workers

## Problème

Un job ne doit pas être exécuté simultanément par plusieurs workers.

## Démarche

Créer un mécanisme de claim :

```text
job
 ↓
CLAIM
 ↓
PROCESSING
```

avec expiration.

Si le worker meurt :

```text
lock expire
 ↓
job récupérable
```

## Tests

```text
[ ] deux workers réclament le même job
[ ] worker crash
[ ] lock expire
[ ] job récupéré
[ ] lock renouvelé pendant traitement long
```

---

# 10. URGENT-08 — Robots.txt

## Problème

Le projet possède un module robots mais la politique robots doit être intégrée comme étape obligatoire avant le crawling.

## Pipeline cible

```text
URL
 ↓
normalize
 ↓
filter
 ↓
robots policy
 ↓
rate limit
 ↓
HTTP
```

## Démarche

Tester :

```text
[ ] robots absent
[ ] robots 200
[ ] robots 404
[ ] robots 403
[ ] robots 500
[ ] Disallow
[ ] Allow
[ ] User-Agent spécifique
[ ] Crawl-delay
[ ] Sitemap
```

## Recommandation

Identifier clairement le crawler :

```text
YennengaSpider/<version>
```

Ne pas se faire passer pour Chrome.

---

# 11. URGENT-09 — SSL

## Problème

Le développement utilise actuellement une configuration permettant de désactiver la vérification SSL.

## Démarche

En production :

```text
VERIFY_SSL=true
```

obligatoire.

Prévoir des tests sur :

```text
[ ] certificat valide
[ ] certificat invalide
[ ] certificat expiré
[ ] chaîne incorrecte
```

---

# 12. URGENT-10 — SSRF

## Problème

Un crawler qui accepte des URLs externes peut devenir un vecteur SSRF.

Exemple dangereux :

```text
http://127.0.0.1
http://localhost
http://10.x.x.x
http://192.168.x.x
```

## Démarche

Avant chaque requête :

```text
URL
 ↓
DNS
 ↓
IP
 ↓
validation
 ↓
blocage réseau privé
 ↓
HTTP
```

## À bloquer

```text
localhost
127.0.0.0/8
10.0.0.0/8
172.16.0.0/12
192.168.0.0/16
link-local
metadata endpoints
```

## Recommandation

Traiter la sécurité réseau comme une fonctionnalité fondamentale, pas comme une finition.

---

# 13. PRIORITÉ HAUTE — QUALITÉ DES DONNÉES

## HIGH-01 — Canonicalisation

Normaliser :

```text
slash final
http/https
hostname
fragment
query parameters
encoding
case
```

Objectif :

```text
10 URLs
 ↓
1 représentation canonique
```

---

# 14. HIGH-02 — Hash du contenu

Chaque page doit pouvoir avoir :

```text
content_hash
```

Exemple :

```text
URL
content
   ↓
SHA-256
   ↓
hash
```

Cela permet :

```text
même contenu
        ↓
détection
```

et plus tard :

```text
ancienne version
       ↓
nouvelle version
       ↓
diff
```

---

# 15. HIGH-03 — Relations entre pages

La table `links` doit être réellement alimentée.

Exemple :

```text
A ─────► B
A ─────► C
B ─────► D
C ─────► D
```

Cela permettra plus tard de construire le graphe du Web burkinabè.

---

# 16. HIGH-04 — Documents

Actuellement, les documents comme PDF sont fortement limités.

À terme :

```text
HTML
PDF
DOCX
XLSX
PPTX
```

doivent avoir des pipelines spécialisés.

Ne pas tout parser dans le même worker.

Architecture :

```text
             URL
              │
       Content-Type
              │
      ┌───────┼────────┐
      ▼       ▼        ▼
    HTML     PDF     OFFICE
      │       │        │
      ▼       ▼        ▼
   parser  extractor parser
      │       │        │
      └───────┼────────┘
              ▼
          metadata
```

---

# 17. HIGH-05 — Métadonnées

Pour chaque page :

```text
url
canonical_url
domain
status_code
content_type
content_length
title
description
language
charset
content_hash
first_seen
last_seen
last_crawled
crawl_duration
```

À terme :

```text
author
publication_date
modified_date
```

---

# 18. PRIORITÉ HAUTE — TESTS

Le projet doit passer d'environnements de test ponctuels à une vraie stratégie.

## Tests unitaires

```text
[ ] URL normalization
[ ] URL validation
[ ] filters
[ ] HTML parser
[ ] robots parser
[ ] sitemap parser
[ ] retry calculation
[ ] priority
[ ] hashing
```

## Tests intégration

```text
[ ] crawler + Redis
[ ] crawler + PostgreSQL
[ ] worker + Redis
[ ] worker + PostgreSQL
[ ] robots + crawler
[ ] sitemap + crawler
```

## Tests résilience

```text
[ ] Redis crash
[ ] PostgreSQL crash
[ ] worker crash
[ ] network failure
[ ] DNS failure
[ ] timeout
```

## Tests concurrence

```text
[ ] 2 workers
[ ] 5 workers
[ ] 10 workers
[ ] 50 workers
```

## Tests charge

```text
10 000 URLs
100 000 URLs
1 000 000 URLs
```

---

# 19. PRIORITÉ HAUTE — OBSERVABILITÉ

Le système doit pouvoir répondre à :

```text
Combien de jobs ?
Combien en cours ?
Combien échouent ?
Pourquoi ?
Combien de retries ?
Combien de pages/minute ?
Quel domaine pose problème ?
Quel worker est lent ?
```

Ajouter des métriques :

```text
crawl_jobs_total
crawl_success_total
crawl_failure_total
crawl_retry_total
crawl_duration_seconds
queue_depth
processing_jobs
http_2xx_total
http_3xx_total
http_4xx_total
http_5xx_total
```

---

# 20. PRIORITÉ HAUTE — LOGS

Les logs doivent devenir structurés.

Chaque événement important doit contenir :

```text
job_id
url
domain
worker_id
attempt
status
duration
error
```

Exemple :

```text
job_id=abc123
url=https://example.bf/page
worker=worker-04
attempt=2
status=retry
error=timeout
duration=10.2s
```

Éviter les logs impossibles à corréler.

---

# 21. PRIORITÉ MOYENNE — INDEXATION

Une fois le crawler fiable :

```text
pages
 ↓
index
 ↓
search
```

Commencer simplement avec PostgreSQL Full Text Search.

Ne pas installer OpenSearch juste parce que ça fait sérieux.

Passer à OpenSearch uniquement lorsque le volume ou les besoins le justifient.

---

# 22. PRIORITÉ MOYENNE — API

Créer progressivement une API :

```text
GET /api/search
GET /api/pages/:id
GET /api/sites/:id
GET /api/domains
GET /api/statistics
```

Puis documenter avec OpenAPI.

---

# 23. PRIORITÉ MOYENNE — OBSERVATOIRE

Créer une interface montrant :

```text
Sites découverts
Pages crawlées
Documents
Erreurs
Disponibilité
Nouveaux contenus
Domaines
Volume quotidien
```

Dashboard simple.

Pas besoin de construire un cockpit de la NASA dès la version 0.1.

---

# 24. PRIORITÉ MOYENNE — ARCHIVAGE

Une page ne doit pas seulement être enregistrée comme :

```text
URL + contenu actuel
```

Mais éventuellement :

```text
URL
 │
 ├── version 1
 ├── version 2
 ├── version 3
 └── version N
```

Avec :

```text
timestamp
hash
content
metadata
```

Cela transforme Yennenga en système de mémoire numérique.

---

# 25. PRIORITÉ MOYENNE — STOCKAGE OBJET

Ne pas mettre éternellement tous les contenus volumineux dans PostgreSQL.

Architecture future :

```text
PostgreSQL
    │
    ├── metadata
    ├── URLs
    ├── relations
    └── hashes

Object Storage
    │
    ├── HTML
    ├── PDF
    ├── documents
    └── snapshots
```

MinIO en développement peut suffire.

Puis stockage compatible S3 en production si nécessaire.

---

# 26. PRIORITÉ MOYENNE — GRAPHE DU WEB BURKINABÈ

Une fois `links` fiable :

```text
sites
  │
  ├── links
  │
  ▼
graph
```

Permettre d'analyser :

```text
sites les plus connectés
institutions centrales
communautés
relations entre domaines
évolution du réseau
```

C'est une vraie possibilité différenciante du projet.

---

# 27. PRIORITÉ MOYENNE — MONITORING DES SITES

Yennenga pourrait surveiller :

```text
site disponible
site indisponible
page modifiée
certificat expiré
nouveau contenu
```

Exemple :

```text
site.bf

99.98% disponibilité

Dernier changement :
22/08/2026 13:42

Dernier crawl :
22/08/2026 15:01
```

---

# 28. PRIORITÉ MOYENNE — DATASET

Une fois suffisamment mature, publier éventuellement des datasets :

```text
domaines.bf
pages publiques
metadata
relations
historique
```

Avec des règles strictes sur :

```text
robots
copyright
données personnelles
conditions d'utilisation
```

---

# 29. PRIORITÉ FUTURE — IA

L'IA ne doit commencer qu'après la constitution d'un corpus fiable.

Pipeline :

```text
CRAWL
 ↓
CLEAN
 ↓
NORMALIZE
 ↓
INDEX
 ↓
CLASSIFY
 ↓
EMBED
 ↓
SEARCH
 ↓
RAG / IA
```

Applications possibles :

```text
classification automatique
résumé
recherche sémantique
détection de thèmes
détection de changement
assistant documentaire
```

---

# 30. CE QU'IL NE FAUT PAS FAIRE MAINTENANT

Ne pas ajouter immédiatement :

```text
[ ] Kubernetes
[ ] Kafka
[ ] 20 microservices
[ ] IA
[ ] application mobile
[ ] dashboard énorme
[ ] blockchain
[ ] système de recommandations
[ ] architecture distribuée complexe
```

Le projet est encore jeune.

La complexité doit être gagnée par le besoin réel.

---

# 31. ARCHITECTURE CIBLE PROGRESSIVE

## Version actuelle

```text
Crawler
   │
Redis
   │
Workers
   │
PostgreSQL
```

## Version robuste

```text
Scheduler
    │
Redis Streams
    │
Workers
    │
PostgreSQL
    │
Object Storage
```

## Version plateforme

```text
                 API
                  │
             ┌────┴────┐
             │         │
          Search    Dashboard
             │         │
             └────┬────┘
                  │
               Index
                  │
        ┌─────────┴─────────┐
        │                   │
   PostgreSQL          Object Storage
        │
        │
     Crawler
        │
   Redis Streams
        │
     Workers
```

---

# 32. ROADMAP PAR VERSION

## YENNENGA 0.1 — POC

Objectif :

> Faire fonctionner le crawler.

Statut :

```text
🟢 atteint
```

---

## YENNENGA 0.2 — ROBUST

Objectif :

> Ne perdre aucun job.

À réaliser :

```text
[ ] processing
[ ] ACK
[ ] recovery
[ ] retry fiable
[ ] DLQ
[ ] déduplication
[ ] transactions
[ ] tests
```

---

## YENNENGA 0.3 — SAFE

Objectif :

> Crawler propre et sécurisé.

```text
[ ] robots
[ ] rate limiting
[ ] SSL
[ ] User-Agent
[ ] SSRF protection
[ ] timeouts
[ ] limites de taille
```

---

## YENNENGA 0.4 — SCALE

Objectif :

> Supporter de gros volumes.

```text
[ ] plusieurs workers
[ ] benchmark
[ ] load tests
[ ] Redis optimisé
[ ] PostgreSQL optimisé
[ ] partitionnement si nécessaire
[ ] monitoring
```

---

## YENNENGA 0.5 — INDEX

Objectif :

> Transformer le corpus en moteur de recherche.

```text
[ ] index
[ ] recherche
[ ] ranking
[ ] filtres
[ ] API
```

---

## YENNENGA 0.6 — OBSERVER

Objectif :

> Observer le Web burkinabè.

```text
[ ] dashboard
[ ] disponibilité
[ ] nouveaux contenus
[ ] statistiques
[ ] domaines
[ ] évolution temporelle
```

---

## YENNENGA 0.7 — ARCHIVE

Objectif :

> Préserver l'histoire numérique.

```text
[ ] snapshots
[ ] versions
[ ] hash
[ ] stockage objet
[ ] comparaison de versions
```

---

## YENNENGA 0.8 — GRAPH

Objectif :

> Construire le graphe du Web burkinabè.

```text
[ ] links
[ ] relations
[ ] graph
[ ] statistiques réseau
```

---

## YENNENGA 0.9 — DATA

Objectif :

> Rendre les données exploitables.

```text
[ ] API
[ ] datasets
[ ] documentation
[ ] OpenAPI
[ ] exports
```

---

## YENNENGA 1.0 — PLATFORM

Objectif :

> Devenir une véritable plateforme nationale d'exploration et de connaissance du Web public.

```text
Crawler
+
Corpus
+
Search
+
Observatoire
+
Archive
+
API
```

---

# 33. APRÈS 1.0 — IA

Seulement après avoir obtenu :

```text
CORPUS FIABLE
       ↓
INDEX
       ↓
HISTORIQUE
       ↓
METADATA
       ↓
IA
```

Possibilités :

```text
Yennenga Search
Yennenga Assistant
Yennenga Knowledge
Yennenga Monitor
```

---

# 34. CRITÈRES POUR PASSER À L'ÉTAPE SUIVANTE

Ne passer à la phase suivante que si les critères sont atteints.

## 0.2 → 0.3

```text
[ ] aucune perte de job détectée
[ ] recovery fonctionnel
[ ] retry fonctionnel
[ ] DLQ fonctionnelle
[ ] tests concurrence OK
[ ] DB failure récupérable
```

## 0.3 → 0.4

```text
[ ] robots fonctionnel
[ ] SSRF protégé
[ ] SSL validé
[ ] rate limiting fonctionnel
```

## 0.4 → 0.5

```text
[ ] benchmark réalisé
[ ] charge testée
[ ] monitoring opérationnel
[ ] PostgreSQL maîtrisé
[ ] Redis maîtrisé
```

## 0.5 → 0.6

```text
[ ] recherche fiable
[ ] index cohérent
[ ] ranking acceptable
[ ] API stable
```

## 0.6 → 0.7

```text
[ ] historique fiable
[ ] snapshots fiables
[ ] stockage durable
```

---

# 35. TEST FINAL DE RÉSILIENCE

Le test le plus important du projet doit devenir :

```text
1. Injecter 100 000 URLs
2. Lancer plusieurs workers
3. Faire tomber Redis
4. Redémarrer Redis
5. Faire tomber PostgreSQL
6. Redémarrer PostgreSQL
7. Tuer plusieurs workers
8. Restaurer les workers
9. Vérifier les retries
10. Vérifier la DLQ
11. Comparer jobs injectés / jobs terminés
```

Objectif :

```text
jobs injectés
=
jobs réussis
+
jobs retry
+
jobs DLQ
```

Et surtout :

```text
jobs injectés
≠
jobs mystérieusement disparus
```

Le fameux :

```text
"Redis: 0 jobs"
```

ne doit plus jamais signifier :

> « aucune idée de ce qui est arrivé aux jobs. »

---

# 36. RECOMMANDATION D'ARCHITECTE

Ne réécris pas Yennenga Spider maintenant.

Fais une transformation progressive :

```text
POC
 ↓
ROBUSTESSE
 ↓
FIABILITÉ
 ↓
SÉCURITÉ
 ↓
TESTS
 ↓
SCALABILITÉ
 ↓
INDEX
 ↓
OBSERVATOIRE
 ↓
ARCHIVE
 ↓
API
 ↓
IA
```

Chaque étape doit être démontrée par des tests.

---

# 37. PRIORITÉ ABSOLUE POUR LE PROCHAIN TRAVAIL

Le prochain sprint doit porter uniquement sur :

```text
SPRINT 01 — YENNENGA RESILIENCE
```

### Objectif

Rendre le système capable de survivre aux pannes.

### Travaux

```text
[ ] définir JobState
[ ] QUEUED
[ ] PROCESSING
[ ] SUCCESS
[ ] FAILED
[ ] RETRY
[ ] DEAD
[ ] implémenter ACK
[ ] implémenter recovery
[ ] sécuriser retry
[ ] corriger priorité
[ ] corriger déduplication
[ ] corriger propagation des erreurs DB
[ ] transactions PostgreSQL
[ ] tests worker crash
[ ] tests Redis crash
[ ] tests DB crash
[ ] tests concurrence
```

### Condition de validation

```text
1000 jobs
+
5 workers
+
crash aléatoire
=
aucune perte silencieuse
```

Tant que ce test n'est pas vert :

> **pas de nouvelle grosse fonctionnalité.**

---

# 38. PRINCIPLE DIRECTEUR DU PROJET

Chaque nouvelle fonctionnalité doit répondre à trois questions :

```text
1. Est-elle utile au produit ?
2. Est-elle fiable ?
3. Peut-elle fonctionner lorsque le volume augmente ?
```

Et surtout :

```text
"Si Yennenga doit crawler 10 000 000 de pages,
est-ce que cette décision reste valable ?"
```

Si la réponse est non :

```text
NE PAS AJOUTER.
```

---

# 39. OBJECTIF FINAL

Yennenga Spider doit progressivement passer de :

```text
"un crawler que j'ai développé"
```

à :

```text
"une infrastructure qui collecte,
organise, indexe, observe et préserve
une partie du patrimoine numérique public
du Burkina Faso."
```

C'est cette deuxième vision qui peut donner au projet une vraie portée nationale.

Et elle commence paradoxalement par quelque chose de beaucoup moins spectaculaire :

```text
UN JOB REDIS NE DOIT JAMAIS ÊTRE PERDU.
```

C'est la première brique de la résilience.