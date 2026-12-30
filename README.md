<p align="center">
  <img src="docs/icon.png" width="110" alt="Elli Wallbox Cloud Icon">
</p>

# Unofficial Home Assistant Integration for Elli Wallboxes (MID Meter & Sessions)

> [!IMPORTANT]
> **Unofficial Community Project / Trademark Notice:**  
> This is an independent, non-commercial, open-source community project. It is **not** affiliated with, endorsed by, sponsored by, or officially supported by **Elli (Volkswagen Group Charging GmbH)**, **Volkswagen AG**, **EVBox**, or any of their subsidiaries.  
> All product names, logos, and trademarks are the property of their respective owners and are referenced solely to describe technical compatibility.  
> Use of this integration is entirely at your own risk (see [LICENSE](LICENSE)).

---

## Überblick (Deutsch)

Diese Home-Assistant-Integration (`elli_cloud`) ruft die **echten Ladedaten und MID-Zählerwerte** deiner kompatiblen Wallbox (z. B. Elli Charger Pro / Connect Gen 1 & Gen 2) über dein eigenes Elli-App-Konto ab – mithilfe der Open-Source-Bibliothek [`elli-client`](https://github.com/marcszy91/elli-client) (MIT-Lizenz).

Sie ergänzt lokale Integrationen wie [OpenWallbox](https://github.com/Olf1337/openwallbox) ideal, da Wallboxen der 1. Generation lokal weder Live-Ladeleistung noch den internen MID-Zählerstand ausgeben.

<p align="center">
  <img src="docs/screenshot-sensors.png" width="100%" alt="Home Assistant Sensoren der Elli Wallbox Cloud Integration">
</p>

### Funktionen & Sensoren

Pro eingerichteter Wallbox werden folgende Entitäten erstellt:

| Entität | Beschreibung | Einheit / Typ |
|---|---|---|
| **Ladeleistung** | Aktuelle Ladeleistung während des Ladens | `W` (`power`, `measurement`) |
| **Aktuelle Sitzung** | Geladene Energie des laufenden Ladevorgangs (MID-Zähler) | `kWh` (`energy`, `total`) |
| **Letzter Ladevorgang** | Abgeschlossene Sitzung inkl. Start-/Stoppzeit & RFID-Karte | `kWh` (`energy`) |
| **Gesamtenergie (MID)** | Summe aller erfassten Ladevorgänge (direkt fürs HA-Energie-Dashboard) | `kWh` (`energy`, `total_increasing`) |
| **Energie dieses Jahr** | Geladene Energie im laufenden Kalenderjahr (Attribut: Anzahl Sitzungen) | `kWh` (`energy`) |
| **Energie diesen Monat** | Geladene Energie im laufenden Monat (Attribut: Anzahl Sitzungen) | `kWh` (`energy`) |
| **Status** | `Lädt` / `Angeschlossen` / `Bereit` (Attribute: Modell, Firmware, Seriennummer) | Text |
| **Fahrzeug angeschlossen** | `An`, sobald eine aktive Ladesitzung vorliegt | `binary_sensor` (`plug`) |

### Sicherheit & Datenschutz

- **Kein Passwort in Home Assistant:** Die Anmeldung erfolgt interaktiv über OAuth2 mit PKCE direkt in deinem eigenen Browser. Home Assistant sieht und speichert dein Elli-Passwort **nicht**.
- **Kein CAPTCHA-/Turnstile-Bypass:** Sicherheitsprüfungen (z. B. Cloudflare Turnstile) werden ausschließlich regulär durch dich selbst im Browser gelöst.
- **Automatische Token-Verlängerung:** Nach der einmaligen Anmeldung speichert Home Assistant ausschließlich das OAuth2-Refresh-Token in deiner lokalen HA-Konfiguration und erneuert es automatisch (inkl. Token-Rotation).
- **Schonendes Polling:** Standard-Abfrageintervall 60 Sekunden (einstellbar zwischen 30 und 600 Sekunden); historische Ladeberichte werden zwischengespeichert und nur alle 15 Minuten bzw. direkt nach Abschluss eines Ladevorgangs aktualisiert.

---

### Installation

#### Option 1: HACS (Custom Repository)

1. Öffne **HACS** in Home Assistant.
2. Klicke oben rechts auf das Menü (`⋮`) → **Benutzerdefinierte Repositories** (*Custom repositories*).
3. Trage die URL dieses GitHub-Repositories ein (`https://github.com/TommyMann1234/ha-elli-cloud`) und wähle die Kategorie **Integration**.
4. Lade **Elli Wallbox Cloud (Unofficial)** herunter und **starte Home Assistant neu**.

#### Option 2: Manuelle Installation

1. Kopiere den Ordner `custom_components/elli_cloud` in dein Home-Assistant-Konfigurationsverzeichnis unter `/config/custom_components/elli_cloud`.
2. **Starte Home Assistant neu** (`elli-client==1.5.0` wird automatisch von Home Assistant installiert).

---

### Einrichtung (Einmaliger Browser-Login mit PKCE)

1. Gehe in Home Assistant zu **Einstellungen → Geräte & Dienste → + Integration hinzufügen** und suche nach **Elli Wallbox Cloud (Unofficial)**.
2. Im Assistenten erscheint der Link **Bei Elli anmelden**.

#### Methode A: Direkt im Browser (Windows, macOS, Linux – ohne Hilfsskript)

1. Öffne einen **neuen Browser-Tab** (Chrome / Edge / Firefox).
2. Drücke dort **zuerst `F12`** (Entwicklertools) → Tab **Network** → aktiviere **Preserve log / Keep log** → setze den Filter auf **Doc**.
3. Kopiere die Link-Adresse von **Bei Elli anmelden** aus Home Assistant (Rechtsklick → *Link-Adresse kopieren*) in die Adresszeile dieses Tabs und drücke `Enter`.
4. Melde dich normal mit deinem Elli-App-Konto an (warte auf den grünen Haken und klicke auf **Fortfahren**).
   > **Hinweis:** Im normalen Desktop-Browser bleibt die Login-Seite scheinbar stehen, da `com.elli.ios.emsp://` auf dem PC nicht registriert ist – das ist normal!
5. Klicke im **Network**-Tab auf den Eintrag **`resume?state=...`** (Status **`302`**).
6. Kopiere rechts unter **Headers → Response Headers** den kompletten Wert hinter **`location:`** (beginnt mit `com.elli.ios.emsp://login.elli.eco/ios/com.elli.ios.emsp/callback?code=...&state=...`) und füge ihn in Home Assistant in das Feld **Callback-URL** ein.

#### Methode B: Optionales Windows-Hilfsskript (ohne `F12`)

Falls du unter Windows nicht in den Entwicklertools suchen möchtest, liegt im Ordner `tools/` ein kleines, transparentes Python-Hilfsskript:

```powershell
python tools/windows_oauth_helper.py capture "HIER_DEN_LOGIN_LINK_AUS_HA_EINFUEGEN"
```

Das Skript registriert **nur temporär** einen Handler unter `HKEY_CURRENT_USER\Software\Classes\com.elli.ios.emsp` (keine Admin-Rechte nötig), öffnet deinen Standardbrowser, gibt nach deiner Anmeldung die empfangene Callback-URL auf der Konsole aus und löscht den temporären Registry-Eintrag sofort automatisch wieder.

---

### Tipp: Kombination mit OpenWallbox

Wenn du zusätzlich [OpenWallbox](https://github.com/Olf1337/openwallbox) nutzt, kannst du die neuen MID-Zähler-Sensoren direkt auf der OpenWallbox-Seite unter **Einstellungen → Ladewerte** verknüpfen:
- **Ladeleistung:** `sensor.<name>_ladeleistung`
- **Geladen (Sitzung):** `sensor.<name>_aktuelle_sitzung`
- **Insgesamt geladen:** `sensor.<name>_gesamtenergie_mid`
- **Fahrzeug angeschlossen:** `binary_sensor.<name>_fahrzeug_angeschlossen`

---

## English Summary

Unofficial Home Assistant custom integration (`elli_cloud`) for reading live charging power, session energy, and accumulated **MID meter** energy statistics from compatible wallboxes via your own Elli app account using the MIT-licensed [`elli-client`](https://github.com/marcszy91/elli-client) library.

- **Entities:** Live charging power (`W`), active session energy (`kWh`), last completed session (`kWh`), total accumulated MID energy (`kWh`, `total_increasing` for the HA Energy Dashboard), yearly & monthly energy (`kWh`), charging status, and vehicle connected binary sensor.
- **Interactive PKCE Login:** No passwords are stored in Home Assistant and no CAPTCHA/Turnstile challenges are automated or bypassed. You sign in once in your normal browser and paste the OAuth callback URL (`com.elli.ios.emsp://...` from DevTools → Network → `resume?state=...` → Response Headers `location:`), after which Home Assistant automatically refreshes and rotates the OAuth2 refresh token.
- **Installation:** Add this repository as a **HACS Custom Repository** (category: Integration) or copy `custom_components/elli_cloud` into `/config/custom_components/elli_cloud`, restart Home Assistant, and add **Elli Wallbox Cloud (Unofficial)** under **Settings → Devices & Services**.

---

## Credits & License

- Built on top of [`elli-client`](https://github.com/marcszy91/elli-client) (MIT License) — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Released under the [MIT License](LICENSE).
- **Disclaimer:** This software is provided "as is", without warranty of any kind. Because it relies on an undocumented third-party API, functionality may change or stop working at any time without notice.
