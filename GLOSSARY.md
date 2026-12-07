<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text

Dieses Glossar beschreibt, wem eine Aufnahme gehört und wie eine Person Zugang zu ihren Aufnahmen erhält.

## Konten und Aufnahmen

**Benutzerkonto**

Das Konto einer Person innerhalb einer Audio-zu-Text-Installation. Es kann **Eigentümer** von Aufnahmen sein und behält diese auch bei einer Änderung des Anmeldenamens.

**Anmeldeidentität**

Die Identität, anhand derer die gewählte Anmeldeart eine Person ihrem **Benutzerkonto** zuordnet. Bei Microsoft Entra ist sie durch den Mandanten und das Benutzerobjekt bestimmt, bei der lokalen Anmeldung durch den innerhalb der Installation eindeutigen Anmeldenamen.

**Microsoft-Dateiverbindung**

Die gesonderte Freigabe eines **Benutzerkontos** für den Zugriff auf Microsoft-365-Dateien. Das Konto kann sich auch ohne diese Freigabe anmelden und eigene Aufnahmen besitzen.

**Entra-Freigabe**

Die durch eine Microsoft-Anmeldung bestätigte Berechtigung, Audio-zu-Text als Benutzer oder Administrator zu verwenden. Eine erneute **Entra-Freigabe** für dieselbe **Anmeldeidentität** führt zum bisherigen **Benutzerkonto**.

**Manuelle Kontosperre**

Eine von einem Administrator in Audio-zu-Text gesetzte Sperre für ein **Benutzerkonto**. Sie gilt unabhängig von der **Entra-Freigabe**, bis ein Administrator sie ausdrücklich aufhebt.

**Eigentümer**

Das **Benutzerkonto**, dem eine Aufnahme mit ihrem Auftrag und Transkript gehört. Die Administrationsrolle gewährt für sich allein keinen Zugriff auf Aufnahmen anderer Konten.

**Nicht zugeordnete Bestandsaufnahme**

Eine Aufnahme aus einem älteren Installationsstand, für die kein **Eigentümer** feststeht. Ein übereinstimmender Name oder eine erste Anmeldung begründet keine Zuordnung.
