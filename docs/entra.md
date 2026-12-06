<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Entra und Microsoft 365

1. In [Microsoft Entra](https://entra.microsoft.com/) eine App namens **Audio-zu-Text** registrieren: Konten nur im eigenen Organisationsverzeichnis (Single Tenant).
2. Unter «Authentifizierung» eine **Web**-Plattform mit **beiden** Umleitungs-URIs anlegen:
   `https://audio.example.com/auth/callback` für die Anmeldung und
   `https://audio.example.com/m365/callback` für den optionalen Dateizugriff.
   Bei geänderter Domain oder Port die exakten Adressen aus `/auth/setup` übernehmen.
   Implicit Grant ist nicht erforderlich; verwendet wird der Authorization Code Flow mit PKCE.
3. Unter «App-Rollen» zwei Rollen für **Benutzer/Gruppen** anlegen. Ihre Werte müssen
   genau **Audio.User** und **Audio.Admin** lauten. Die Admin-Rolle enthält auch alle
   normalen Benutzerfunktionen. Es gibt keine automatische Administratorvergabe beim ersten Login.
4. Unter «Unternehmensanwendungen» → diese App → «Eigenschaften» **Zuweisung erforderlich?
   Ja** einstellen. Unter «Benutzer und Gruppen» das Betreiberkonto der Rolle **Audio.Admin**,
   weitere berechtigte Konten **Audio.User** zuweisen. Ohne eine dieser Rollen lehnt die App
   die Anmeldung ab. MFA und Conditional Access werden im eigenen Entra-Mandanten verwaltet.
5. Für OneDrive und SharePoint unter Microsoft Graph die **delegierten** Berechtigungen
   `Files.Read` und `Sites.Read.All` hinzufügen. Falls eure Richtlinien es verlangen,
   Administratorzustimmung erteilen. Die App-Anmeldung fordert nur `openid` und `profile`;
   Graph-Lesezugriff und `offline_access` kommen beim separaten Verbinden hinzu.
6. Einen geheimen Clientschlüssel erstellen. Die Ersteinrichtung erfolgt **auf dem Docker-Rechner**:

   ```sh
   docker compose exec web python -m app.manage configure-entra
   ```

   Mandanten-ID, Anwendungs-ID und den **Wert** des Clientschlüssels eingeben. Die
   Schlüsseleingabe ist verdeckt; der Wert wird verschlüsselt in PostgreSQL gespeichert.
   Es gibt kein öffentliches Ersteinrichtungsformular. Alternativ können die drei
   `M365_*`-Variablen in `.env` gesetzt und die Container neu erstellt werden.
   Ein Neustart ist nach Einrichtung über den lokalen Befehl nicht erforderlich.
7. [Anmelden](https://audio.example.com/auth/login). Lokale Aufnahmen benötigen
   keine Graph-Freigabe. Unter «Einstellungen → Microsoft-Verbindung» **OneDrive und SharePoint freigeben**
   wählen und dasselbe Konto verwenden. Ein anderes Microsoft-Konto wird abgewiesen.
8. Unter **Microsoft 365** OneDrive oder SharePoint wählen. In SharePoint zuerst eine
   Website und Dokumentbibliothek öffnen. Bis zu 20 Audiodateien auswählen und
   **Auswahl transkribieren** klicken.

Administratoren können die Konfiguration später unter «Einstellungen → Microsoft-Verbindung» ändern,
beispielsweise einen ablaufenden Clientschlüssel ersetzen. Eine Änderung der Mandanten-
oder Anwendungs-ID beendet vorhandene Sitzungen und entfernt gespeicherte Graph-Tokens.
Bei verlorener Entra-Konfiguration bleibt der lokale Einrichtungsbefehl verfügbar.
`docker compose exec web python -m app.manage status` zeigt den Einrichtungsstatus ohne Geheimnisse.

## Externe Benutzer

Die Anwendung akzeptiert Identitäten und App-Rollen aus dem konfigurierten Mandanten.
Benutzer eines anderen Mandanten benötigen gegebenenfalls einen B2B-Gastzugang und
die App-Rolle `Audio.User` in diesem Mandanten. Die mandantenübergreifenden Richtlinien
müssen den Zugriff erlauben. Die Anwendung vergibt keine Rechte automatisch anhand
einer E-Mail-Domain. Die Einrichtung ist in [Microsofts B2B-Dokumentation](https://learn.microsoft.com/en-us/entra/external-id/what-is-b2b) beschrieben.

Microsoft-Graph-Dateizugriff wird separat verbunden. Eine erfolgreiche Gastanmeldung
bedeutet nicht automatisch Zugriff auf das OneDrive im Heimatmandanten des Gasts.
