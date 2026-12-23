# Börskoll

Nyheter och kursrörelser för 20 svenska bolag. Körs gratis på GitHub, utan AI.

## Kom igång

1. **Settings → Pages → Source:** välj *GitHub Actions*.
2. **Settings → Secrets and variables → Actions:** lägg till
   - `EODHD_KEY`: din gratisnyckel från eodhd.com
   - `APP_PASSWORD`: ett eget lösenord på minst 10 tecken. Du skriver det i appen för att låsa upp kurserna.
3. **Actions → Uppdatera → Run workflow.** Sidans adress visas när körningen är klar.

Utan nyckel fungerar nyheterna men inte kurserna.

## Bra att veta

- Byt bolag i `companies.json`. Högst 20, eftersom gratisplanen ger 20 anrop per dag.
- `slugs` är bolagets namn i adressen på news.cision.com. `words` används för övriga källor.
- Kurserna får enligt EODHD:s villkor bara användas privat. Dela därför inte lösenordet.
- GitHub pausar schemat om projektet inte ändrats på 60 dagar. Slå på det igen under Actions.
- Appen ger ingen investeringsrådgivning.
