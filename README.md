# Price Trend

Suivi personnel du prix et du stock de la whey (hydrolysée, isolate), de la créatine et du glycinate de magnésium sur gymstore.vn et wheystore.vn.

## Fonctionnement

- `scraper/scrape.py` relève les prix une fois par jour et n'ajoute un point à l'historique que si le prix ou le stock a changé. Python seul, aucune dépendance.
- `site/` est une page statique, installable sur Android. Les données sont dans `site/data/`.
- `.github/workflows/update.yml` lance le relevé chaque jour à 06:17 (Vietnam) et publie la page sur GitHub Pages.

gymstore.vn est lu en quelques secondes. wheystore.vn limite le rythme des requêtes : ses fiches sont lues une par une toutes les 65 secondes, soit environ une heure. Ne pas réduire ce délai.

## Mise en ligne sur GitHub

1. Créer un dépôt vide sur GitHub, puis y pousser ce dossier (branche `main`).
2. **Settings → Pages → Source** : choisir **GitHub Actions**.
3. **Actions → Relevé des prix → Run workflow** pour le premier passage.

L'adresse sera `https://<compte>.github.io/<dépôt>/`. Sur Android, l'ouvrir dans Chrome puis **⋮ → Ajouter à l'écran d'accueil**.

Avec un compte GitHub gratuit, Pages exige un dépôt public. GitHub suspend les tâches planifiées d'un dépôt public après 60 jours sans activité ; les relevés quotidiens enregistrés dans le dépôt comptent comme activité.

## Lancer en local

```
python scraper/scrape.py                      # les deux boutiques
python scraper/scrape.py --shop gymstore      # une seule
python -m http.server 8000 --directory site   # puis http://localhost:8000
python -m unittest discover -s tests
```

## Réglages (`scraper/config.json`)

- `type_overrides` : force le type d'un produit dont le titre est ambigu (`hydrolyzed`, `isolate`, `creatine`, `glycinate`).
- `exclude_handles` : produits à ignorer. L'identifiant est la fin de l'adresse du produit.

## Plus tard, sur le Raspberry Pi

Le même script suffit : une ligne cron pour `scrape.py` et un serveur web (nginx ou Caddy) sur le dossier `site/`. L'installation sur Android demande une adresse en HTTPS.
