Write-Host "🌱 Seeding Yennenga Spider..." -ForegroundColor Green

$urls = @(
    "https://www.gouvernement.gov.bf",
    "https://www.primature.gov.bf",
    "https://www.assembleenationale.bf",
    "https://www.sig.gov.bf",
    "https://www.cour-constitutionnelle.bf",
    "https://www.cese.bf",
    "https://www.univ-ouaga.bf",
    "https://www.univ-bobo.bf",
    "https://www.lefaso.net",
    "https://www.sidwaya.bf",
    "https://www.bf1news.bf",
    "https://www.burkina24.com"
)

foreach ($url in $urls) {
    Write-Host "   📌 $url"
    docker exec -it yennenga_redis redis-cli LPUSH urls:to_crawl $url 2>$null
}

Write-Host ""
Write-Host "✅ Seed terminé !" -ForegroundColor Green
$pending = docker exec -it yennenga_redis redis-cli LLEN urls:to_crawl 2>$null
Write-Host "📊 URLs en attente : $pending"
