# Changelog

## [0.6.2] – 2026-12-11

- Fix: Eine ungewöhnliche Antwort beim Login (z. B. Wartungsseite statt JSON) löste fälschlich „Erneut anmelden“ aus. Jetzt gilt nur ein echtes „Login fehlgeschlagen“ (HTTP 401) als falsches Passwort; alles andere ist ein vorübergehender Fehler, die Integration versucht es beim nächsten Abruf einfach wieder.

## [0.6.1] – 2026-12-08

- „Nächstes Essen“ springt nach dem Mittagessen (Standard 12:30, in den Optionen einstellbar) zum nächsten Tag mit Bestellung, statt erst um Mitternacht

## [0.6.0] – 2026-12-08

Erste öffentliche Version.

- Kalender mit dem bestellten Essen; bewusst ausgelassene Tage werden angezeigt
- Sensoren: Essen heute/morgen, nächstes Essen, nicht bestellte Tage (mit Bestellfrist), nächster Tag ohne Bestellung, Milch heute/morgen, Kosten Woche/Monat, Top-10-Gerichte
- Binärsensor „Warenkorb nicht abgeschickt“
- Aktionen `skip_day` / `unskip_day` zum bewussten Auslassen von Tagen
- Bestellfrist einstellbar (Standard 11:00 am Werktag davor)
- Abfrage der aktuellen Wochen alle 15 Minuten, Historie stündlich
- Automatische Neuanmeldung bei abgelaufenem Token, „Erneut anmelden“ bei falschem Passwort, Serverfehler gelten als vorübergehend
