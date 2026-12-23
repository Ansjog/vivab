# Vivab för Home Assistant

Visar när Vivab tömmer dina kärl och din slambrunn i **Varberg** och
**Falkenberg**: kalender, en sensor per kärl, påminnelse kvällen före och två
dashboardkort.

Integrationen är inofficiell och har ingen koppling till Vatten & Miljö i Väst
AB. Den läser samma schema som
[adressökningen på vivab.se](https://www.vivab.se/återvinning-avfall/hushallsavfall/hämtning-av-hushållsavfall),
så en ändring där kan göra att den slutar fungera.

## Installera

Kräver Home Assistant 2026.11 eller senare.

**Via Marketplace:** lägg till det här projektet som eget repository (kategori
Integration), ladda ner **Vivab** och starta om Home Assistant.

**För hand:** kopiera mappen `custom_components/vivab` till `custom_components` i
Home Assistants konfigurationsmapp och starta om.

Gå sedan till **Inställningar** > **Enheter och tjänster** > **Lägg till
integration**, sök efter **Vivab** och skriv din adress, till exempel
`Storgatan 1`. Du får se vad som töms där innan något läggs till.

## Det här får du

| Entitet | Visar |
| --- | --- |
| Nästa hämtning | Nästa dag något töms, och vad |
| En sensor per kärl | Kärlets nästa hämtning, med `days_until` och kommande datum |
| Hämtning idag / imorgon / snart | På när det är dags. Antal dagar för "snart" väljs i alternativen |
| Hämtningar | Kalender med alla kända hämtningar |
| Schemaändringar | Händelse när ett datum flyttas eller ett kärl byts |

## Kort

Korten laddas av sig själva. Redigera en dashboard och sök efter **Vivab**.

```yaml
type: custom:vivab-card
layout: tiles          # tiles, list eller none
upcoming: 5            # antal kommande dagar i listan
show_calendar: false   # månadskalender
```

```yaml
type: custom:vivab-bin-card
entity: sensor.storgatan_1_restavfall
```

## Påminnelse kvällen före

```yaml
alias: Ställ ut sopkärlen
triggers:
  - trigger: time
    at: "19:00:00"
conditions:
  - condition: state
    entity_id: binary_sensor.storgatan_1_hamtning_imorgon
    state: "on"
actions:
  - action: notify.mobile_app_min_telefon
    data:
      title: Ställ ut kärlen
      message: >
        Imorgon: {{ state_attr('binary_sensor.storgatan_1_hamtning_imorgon',
        'content_types') | join(' och ') }}
```

## Bra att veta

- Schemat läses var sjätte timme.
- Vivab publicerar datum till årsskiftet. Datum därefter räknas ut ur schemat,
  till exempel "Fredag jämn vecka", tolv veckor framåt. De är märkta som
  preliminära tills Vivab har publicerat dem, eftersom helger kan flytta dem.
- När du får kärlen för närsortering försvinner de gamla kärlens sensorer och de
  nya får egna. Automationer som använder "Hämtning imorgon" påverkas inte.
- Adressen skickas bara till Vivabs kundportal.

Tekniken bakom beskrivs i [docs/API.md](docs/API.md).

## Test

```sh
python -m pytest
node --test tests/card.test.mjs
```

## Tack

Bygger på [SRV återvinning](https://github.com/mattsfalco/srv-atervinning) av
Matthew Falco. Apache License 2.0, se [LICENSE](LICENSE) och [NOTICE](NOTICE).
