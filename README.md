# KI & Robotik Archiv

Durchsuchbares, oeffentliches Archiv der Telegram-Kanaele
[@KI_Superintelligenz](https://t.me/KI_Superintelligenz) (Deutsch) und
[@AI_Superintelligence](https://t.me/AI_Superintelligence) (Englisch).

Live: https://vidaalegria369-oss.github.io/ai-superintelligence-archive/

## Inhalt

- `index.html`: Uebersicht mit Suche und Sprachumschalter (Deutsch / English).
- `posts/`: eine Seite pro Beitrag, jeweils mit Link zum Original auf Telegram.
- `data/posts.json`: gespeicherte Beitraege.
- `sitemap.xml` und `robots.txt`: fuer Suchmaschinen wie Google.
- `scripts/sync_archive.py`: liest nur die oeffentlichen Vorschauen
  `https://t.me/s/KI_Superintelligenz` und `https://t.me/s/AI_Superintelligence`.
  Es braucht keine Tokens und keine API-Schluessel. Pro Kanal werden hoechstens
  3 Seiten gelesen, also die neuesten rund 50 bis 60 Beitraege. Bereits
  gespeicherte Beitraege bleiben erhalten und werden nicht geloescht.

Die oeffentliche Adresse steht als `SITE_URL` in `scripts/sync_archive.py`.

## Taegliche Aktualisierung

Der Workflow `.github/workflows/update-archive.yml` laeuft einmal taeglich
(und bei Bedarf manuell). Er erzeugt die Seiten neu und legt einen Commit auf
`main` an, aber nur wenn sich `data/posts.json` geaendert hat.
GitHub Pages liefert die Dateien direkt aus dem Branch `main` (Ordner `/`) aus.
