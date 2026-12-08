<p align="center"><img src="images/icon.png" width="120" alt=""></p>

# VielfaltMenü für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/aschobba/ha-vielfaltmenue/actions/workflows/validate.yml/badge.svg)](https://github.com/aschobba/ha-vielfaltmenue/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/aschobba/ha-vielfaltmenue)](https://github.com/aschobba/ha-vielfaltmenue/releases)

Zeigt das bei **VielfaltMenü** (Schul- und Kita-Catering, bestellung.vielfaltmenue.com) bestellte Essen in Home Assistant an: Kalender, „Essen heute/morgen“, offene Bestelltage mit Bestellfrist, Milch, Kosten, Warenkorb und die meistbestellten Gerichte.

> [!IMPORTANT]
> **Inoffizielle Integration.** Kein Produkt von VielfaltMenü und nicht mit VielfaltMenü verbunden. Sie liest mit deinem eigenen Konto dieselben Seiten, die auch die Bestellseite im Browser lädt – **nur lesend, sie bestellt oder ändert nie etwas**. Ändert VielfaltMenü die Seite, kann die Integration jederzeit aufhören zu funktionieren. Nutzung auf eigene Verantwortung – bitte vorher den Abschnitt [Nutzungsbedingungen](#nutzungsbedingungen-von-vielfaltmenü--bitte-lesen) lesen (mögliches Risiko: Sperre des eigenen Kundenkontos).

*English: unofficial, read-only Home Assistant integration for the German school catering service VielfaltMenü. Shows ordered meals, open order days with deadlines, milk, costs, cart status and top dishes.*

## Installation

### HACS (empfohlen)

1. HACS → ⋮ → **Benutzerdefinierte Repositories** → `https://github.com/aschobba/ha-vielfaltmenue`, Typ **Integration**.
2. „VielfaltMenü“ in HACS suchen und herunterladen.
3. Home Assistant neu starten.
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen → VielfaltMenü**, dann Kundennummer und Passwort eingeben (dieselben wie auf bestellung.vielfaltmenue.com).

### Manuell

Den Ordner `custom_components/vielfaltmenue` aus dem [neuesten Release](https://github.com/aschobba/ha-vielfaltmenue/releases) nach `/config/custom_components/vielfaltmenue` kopieren, neu starten, Integration hinzufügen.

**Voraussetzung:** Home Assistant 2025.2 oder neuer (das Integrations-Icon wird ab 2026.3 angezeigt).

## Entitäten

| Entität | Zustand | Wichtige Attribute |
|---|---|---|
| `calendar.…_essen` | Ganztägige Termine mit dem bestellten Essen; bewusst ausgelassene Tage als „Kein Essen (bewusst nicht bestellt)“ | Beschreibung mit Menülinie und Milch |
| `sensor.…_essen_heute` / `…_essen_morgen` | Gericht, „Nichts bestellt“, „Bewusst nicht bestellt“ oder „Kein Essen“ | `meals`, `extras`, `offered`, `order_deadline`, `order_open`, `cancel_open`, `skipped` |
| `sensor.…_nachstes_essen` | nächstes bestelltes Gericht – heute bis 12:30 Uhr (einstellbar), danach ab morgen | wie oben, `date` |
| `sensor.…_nicht_bestellte_tage` | Anzahl Tage mit Angebot, offener Bestellfrist und ohne Bestellung | `dates`, `next_date`, `next_deadline`, `deadlines`, `skipped` |
| `sensor.…_nachster_tag_ohne_bestellung` | Datum | `order_open`, `order_deadline`, `days_until`, `offered` |
| `sensor.…_milch_heute` / `…_milch_morgen` | z. B. „Schokomilch“ oder „Keine“ | `ordered`, `available` |
| `sensor.…_kosten_diese_woche` / `…_nachste_woche` | € | `meals`, `milk_and_extras` |
| `sensor.…_kosten_dieser_monat` / `…_letzter_monat` | € (alles Bestellte im Kalendermonat – Vorschau auf die Monatsrechnung) | `meals`, `menu_lines`, `food_types`, `milk` |
| `sensor.…_top_10_gerichte` | meistbestelltes Gericht | `top10`, `top10_text`, `drinks`, `meals_total`, `distinct_dishes`, `since` |
| `binary_sensor.…_warenkorb_nicht_abgeschickt` | an, solange Bestellungen/Abbestellungen unbestätigt im Warenkorb liegen | `items`, `dates` |

Die Entity-IDs enthalten den Namen aus deinem Konto.

## Bestellfrist

Neue Bestellungen sind standardmäßig **bis 11:00 Uhr am Werktag davor** möglich (für Montag also Freitag 11:00) – so steht es bei vielen Einrichtungen unter *Profil verwalten → Bestellzeiten*. Weicht deine Einrichtung ab, die Uhrzeit unter **Konfigurieren** ändern. Feiertage werden nicht berücksichtigt. Abbestellen geht laut Bestellseite meist bis 8:00 Uhr am selben Tag (`cancel_open`).

## Optionen

- **Wochen nach der aktuellen Woche laden** (Standard 2, max. 6)
- **Bestellschluss** (Standard 11:00)
- **„Nächstes Essen“ springt um** (Standard 12:30) – ab dieser Uhrzeit zeigt der Sensor schon das nächste Essen nach heute

## Aktionen

| Aktion | Wirkung |
|---|---|
| `vielfaltmenue.skip_day` | Tage als „bewusst nicht bestellt“ markieren – sie zählen nicht mehr als offen und lösen keine Erinnerung aus |
| `vielfaltmenue.unskip_day` | Markierung zurücknehmen |

```yaml
action: vielfaltmenue.skip_day
data:
  dates:
    - "2026-12-18"
```

Ausgelassene Tage werden in Home Assistant gespeichert und nach einer Woche automatisch vergessen. Ein trotzdem bestelltes Essen hat immer Vorrang.

## Aktualisierung

- Laufende und kommende Wochen (Bestellungen, Warenkorb): alle **15 Minuten**
- Ältere Wochen (Monatskosten) und Bestellhistorie (Top 10): **stündlich**

Läuft das Login-Token ab, meldet sich die Integration still neu an. Wird das Passwort abgelehnt, erscheint in Home Assistant „Erneut anmelden“. Serverfehler gelten als vorübergehend.

## Beispiele

<details>
<summary>Erinnerung: heute 11 Uhr läuft eine Bestellfrist ab</summary>

```yaml
alias: VielfaltMenü – Essen bestellen
triggers:
  - trigger: time
    at: "09:00:00"
conditions:
  - condition: time
    weekday: [mon, tue, wed, thu, fri]
actions:
  - variables:
      due: >
        {% set dl = state_attr('sensor.vielfaltmenu_NAME_nicht_bestellte_tage', 'deadlines') or {} %}
        {{ dl | dictsort | selectattr(1, 'search', '^' ~ now().date().isoformat()) | map(attribute=0) | list }}
  - condition: template
    value_template: "{{ due | count > 0 }}"
  - action: notify.mobile_app_DEIN_HANDY
    data:
      title: "🍽️ Essen bestellen"
      message: "Für {{ due | join(', ') }} ist noch nichts bestellt – Bestellschluss heute 11:00."
```
</details>

<details>
<summary>Assist: „Was gibt es morgen zu essen?“</summary>

```yaml
alias: VielfaltMenü – Sprachfrage
triggers:
  - trigger: conversation
    command:
      - "Was gibt es morgen [in der Schule] zu essen"
actions:
  - set_conversation_response: >
      {% set m = states('sensor.vielfaltmenu_NAME_essen_morgen') %}
      {% if m in ['Kein Essen', 'unknown', 'unavailable'] %}Morgen gibt es kein Schulessen.
      {% elif m == 'Nichts bestellt' %}Für morgen ist kein Essen bestellt.
      {% else %}Morgen gibt es {{ m | regex_replace(' \\(([A-Z, ]+)\\)', '') | replace(' | ', ', dazu ') }}.{% endif %}
```
</details>

<details>
<summary>Dashboard: Top 10 als Markdown</summary>

```yaml
type: markdown
content: >
  {% for z in state_attr('sensor.vielfaltmenu_NAME_top_10_gerichte', 'top10_text') or [] %}
  {{ z }}
  {% endfor %}
```
</details>

## Nutzungsbedingungen von VielfaltMenü – bitte lesen

Die [AGB von VielfaltMenü](https://vielfaltmenue.com/agb/) erwähnen automatisierte Zugriffe nicht ausdrücklich, enthalten aber in **§ 11** Regeln, die für diese Integration relevant sein können:

- Inhalte dürfen nur für **eigene Zwecke** genutzt und nicht weiterverbreitet werden (§ 11.1, § 11.6). Die Integration zeigt deine eigenen Daten nur in deiner eigenen Home-Assistant-Instanz an.
- Der Zugang darf **nicht Dritten überlassen** werden (§ 11.4). Deine Zugangsdaten bleiben in deiner Instanz.
- App und Webseite dürfen nicht verändert, angepasst oder zurückentwickelt werden; gesetzliche Rechte (u. a. zur Herstellung von Interoperabilität) bleiben unberührt (§ 11.5). Die Integration verändert nichts, nutzt aber die Schnittstelle, die auch die Bestellseite verwendet.
- Bei Verdacht auf Verstöße kann VielfaltMenü verwarnen, das **Konto vorübergehend sperren oder ausschließen** (§ 11.7).

**Entscheide selbst, ob du die Integration nutzt.** Wer auf Nummer sicher gehen will, fragt vorher beim VielfaltMenü-Servicecenter nach. Dies ist keine Rechtsberatung. Sollte VielfaltMenü der Nutzung widersprechen, wird das Projekt eingestellt.

Die Testdaten im Ordner `tests/` sind erfunden und enthalten keine Inhalte von VielfaltMenü.

## Datenschutz

Kundennummer und Passwort liegen nur in deiner Home-Assistant-Instanz und werden ausschließlich an `bestellung.vielfaltmenue.com` bzw. `ibs.vielfaltmenue.com` gesendet. Es gibt keine Telemetrie.

## Fehler melden

Bitte ein [Issue](https://github.com/aschobba/ha-vielfaltmenue/issues) anlegen – mit HA-Version, Integrations-Version und dem Log (Einstellungen → System → Protokolle, nach `vielfaltmenue` filtern). **Keine Zugangsdaten oder Tokens posten.**

## Lizenz

[MIT](LICENSE). „VielfaltMenü“ ist ein Name/eine Marke der jeweiligen Inhaberin und wird hier nur zur Beschreibung verwendet.
