# SOLARMAN OpenAPI

## 1. Cererea de acces

Trimite un e-mail la **service@solarmanpv.com** de pe adresa contului din aplicația SOLARMAN Smart:

> **Subject:** OpenAPI access request (SOLARMAN Smart, personal use)
>
> Hello,
>
> I would like to request OpenAPI access (appId and appSecret) for my SOLARMAN Smart account, in order to read the daily production of my own plant into a personal record-keeping application.
>
> - Account e-mail: …
> - Plant name: …
> - Logger / inverter serial number: …
> - Use: read-only, personal, a few requests per day
>
> Thank you!

Răspunsul vine de obicei în câteva zile și conține **appId** și **appSecret**.

## 2. Ce apeluri face aplicația

Toate sunt `POST` cu `?appId=<appId>&language=en` și corp JSON (vezi `solar_evidenta/integrations/solarman.py`).

| Pas | Endpoint | Corp | Răspuns folosit |
|---|---|---|---|
| Token | `/account/v1.0/token` | `appSecret`, `email`, `password` (SHA-256, hex, litere mici) | `access_token`, `expires_in` |
| Centrale | `/station/v1.0/list` | `page`, `size` | `stationList[].id`, `name` |
| Producție pe zile | `/station/v1.0/history` | `stationId`, `timeType: 2`, `startTime`, `endTime` (`YYYY-MM-DD`) | `stationDataItems[]` cu `year`, `month`, `day`, `generationValue` (kWh) |

Antetul este `Authorization: bearer <access_token>`. Cererile se fac lună cu lună.

## 3. Serverul

Serverul implicit este `https://globalapi.solarmanpv.com`. Dacă Solarman îți indică alt domeniu în e-mail (l-au schimbat pentru unele centre de date), pune-l în **Setări → Server API**.

## 4. Erori întâlnite des

| Mesaj | Cauză probabilă |
|---|---|
| `auth appId not found` / `appId or api is locked` | appId greșit sau încă neactivat: scrie-le din nou |
| token gol | e-mail sau parolă greșite (parola e cea din aplicația de pe telefon) |
| nu apare centrala | centrala e în SOLARMAN Business, nu în Smart, și trebuie cerut acces Business |

## 5. Alternativă fără cloud (pentru mai târziu)

Loggerul Wi-Fi al invertorului răspunde în rețeaua de acasă pe portul 8899, prin protocolul Solarman V5. Se poate citi cu [`pysolarmanv5`](https://github.com/jmccrohan/pysolarmanv5). Registrele depind de modelul invertorului.
