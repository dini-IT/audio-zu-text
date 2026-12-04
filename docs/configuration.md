<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Konfiguration

Die vollständige Betreiberkonfiguration steht im
[README unter Konfiguration](../README.md#konfiguration):

- Adresse, Ports, HTTPS, Speicherung und Modelle
- Entra-Anmeldung und dauerhafte Geheimnisse
- Anzeigename, Untertitel, Logo und Farben
- MCP-Dateiimporte, Webhooks und eigene Zertifizierungsstellen
- Erweiterte Einstellungen über Compose-Overrides

[`.env.example`](../.env.example) dient als Referenz, enthält aber keine nutzbaren
Geheimnisse. Für den ersten Start [Getting Started](getting-started.md) verwenden.
Nach Umgebungsänderungen `docker compose up -d` ausführen; ein blosses `restart`
übernimmt keine geänderten Werte.
