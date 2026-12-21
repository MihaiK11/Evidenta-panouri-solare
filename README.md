# ☀️ Evidență Panouri Solare

Aplicație Windows care ține evidența panourilor solare de acasă, în locul tabelului Excel:

- **Producția**: o aduce automat din contul **SOLARMAN Smart**, zi cu zi.
- **Contorul**: citirile se introduc rapid, cu diferența față de ultima citire afișată pe loc.
- **Factura** de la furnizor (FEE-Nord): indexuri, preț, kWh și lei primiți pentru injectare, compensații.
- **Verificarea**: compară factura cu contorul și cu aplicația și arată ce nu se potrivește.
- **Sumarul**: anual și pe luni (produs, consumat, injectat, economie, sold), plus un grafic.
- **Exportul în Excel**, pentru cine vrea tabelul în continuare.

Datele stau local, într-un fișier SQLite (`%APPDATA%\SolarEvidenta\date.db`). Nimic nu pleacă de pe calculator, cu excepția cererilor către Solarman.

---

## Instalare (pentru utilizator)

1. Deschide **Releases** din pagina GitHub și descarcă `SolarEvidenta-Setup-x.y.z.exe`.
2. Rulează installer-ul. Nu cere drepturi de administrator și pune o scurtătură pe Desktop.
3. La prima pornire:
   - **Fișier → Importă Excel-ul vechi…**: aduce producția zilnică, facturile și soldul din tabelul existent.
   - **Solarman → Setări…**: completează contul Solarman (vezi mai jos) și apasă „Încarcă centralele”.
   - **F5** (sau butonul din tab-ul Producție) aduce producția nouă.

### Lunar, cu factura în mână
1. Tab-ul **Contor**: scrie indexurile citite, apoi apasă **Salvează**.
2. Tab-ul **Facturi**: apasă **＋ Factură nouă**. Indexul de început și prețurile se completează singure din luna anterioară. Scrie indexul de sfârșit, kWh injectați și suma.
3. Caseta **Calculat și verificat** arată imediat dacă ceva nu se potrivește.

## Cheia pentru SOLARMAN

Aplicația folosește **SOLARMAN OpenAPI**, iar accesul se cere o singură dată, gratuit:

1. Trimite un e-mail la **service@solarmanpv.com** (model în [`docs/solarman-api.md`](docs/solarman-api.md)).
2. Vei primi un **appId** și un **appSecret**.
3. Introdu-le în **Solarman → Setări**, împreună cu e-mailul și parola contului din aplicația de pe telefon.

Parola și appSecret se păstrează în **Windows Credential Manager**, nu în fișiere și nu în git.

Până primești cheia, producția se poate introduce manual în tab-ul Producție sau importa dintr-un CSV (**Fișier → Importă producție din CSV**).

---

## Structura proiectului

```
solar-evidenta/
├── solar_evidenta/
│   ├── app.py                  # pornirea aplicației
│   ├── config.py               # căi, constante, lunile în română
│   ├── models.py               # Invoice, MeterReading, MonthSummary …
│   ├── db/
│   │   ├── database.py         # SQLite + migrări numerotate
│   │   └── repository.py       # tot accesul la date (UI-ul nu scrie SQL)
│   ├── core/
│   │   └── calculations.py     # calculele lunare și verificările (fără UI, testabile)
│   ├── integrations/
│   │   ├── solarman.py         # clientul SOLARMAN OpenAPI + sincronizare
│   │   └── credentials.py      # secrete în Windows Credential Manager
│   ├── importers/
│   │   ├── excel_legacy.py     # importul Excel-ului vechi (o foaie pe an)
│   │   └── csv_production.py   # import producție din CSV
│   ├── exporters/
│   │   └── excel_report.py     # raport Excel: sumar + grilă zilnică
│   └── ui/                     # interfața PySide6 (Qt)
│       ├── main_window.py      # meniu, tab-uri, sincronizare în fundal
│       ├── summary_tab.py      # 📊 Sumar
│       ├── meter_tab.py        # 🔢 Contor (+ dialogul „Registre”)
│       ├── invoices_tab.py     # 🧾 Facturi
│       ├── production_tab.py   # ☀️ Producție
│       ├── settings_dialog.py
│       └── common.py
├── tests/                      # pytest: calcule, Solarman (simulat), importuri
├── installer/SolarEvidenta.iss # Inno Setup → Setup.exe
├── solar_evidenta.spec         # PyInstaller → .exe
├── scripts/                    # run.bat (dezvoltare), build.ps1 (build local)
├── docs/
└── .github/workflows/          # teste la fiecare push + release la tag
```

Regula de bază: **calculele (`core/`) nu știu de interfață, iar interfața nu scrie SQL.** Așa poți schimba oricând UI-ul (de exemplu într-o aplicație web) fără să atingi logica.

## Cum se calculează (la fel ca în Excel)

| Mărime | Formula |
|---|---|
| Consum din rețea | index sfârșit − index început (factură; dacă lipsește factura, contorul) |
| Cost consum | consum × preț consum |
| Produs | suma zilelor din Solarman |
| Injectat | kWh achitați + reținuți de furnizor |
| Consumat din panouri | produs − injectat |
| Economie | consumat din panouri × preț consum |
| Consum total casă | din rețea + din panouri |
| Sold | sold anterior + primit pt. injectare + compensație + corecții − cost consum |
| **Ieșim în plus** | **primit de la FEE-Nord + compensație + economie − plătit pentru consum** |
| Bani reali | primit + compensație − plătit (fără economie) |

Ideea: energia vândută în rețea o plătește FEE-Nord, energia cumpărată din rețea o plătim noi (mai scump), iar energia produsă și consumată direct în casă, ziua, nu apare pe factură — e „economia”. Sumarul arată rezultatul pe lună, trimestru sau an.

**Verificări automate:** consumul de pe factură față de contor, injectarea de pe factură față de contor, suma primită față de kWh × preț, continuitatea indexurilor între facturi, zilele fără producție și injectarea mai mare decât producția.

Toleranța (implicit 2 kWh sau 2%) se schimbă din Setări.

## Adaugi lucruri pe parcurs

- **Ce se citește de pe contor:** **Contor → Registre…** → adaugă un registru (de exemplu „Tarif noapte”). Nu e nevoie de cod.
- **Un câmp nou în baza de date:** adaugă o migrare nouă la finalul `MIGRATIONS` în `db/database.py`. Nu modifica migrările vechi, iar la pornire se aplică singură.
- **Un calcul nou:** se adaugă în `core/calculations.py`, cu test în `tests/test_calculations.py`.

## Dezvoltare

```bat
git clone https://github.com/<user>/solar-evidenta.git
cd solar-evidenta
scripts\run.bat              :: creează .venv, instalează, pornește
.venv\Scripts\python -m pytest
```

Build local pentru `.exe` și installer: `powershell -ExecutionPolicy Bypass -File scripts\build.ps1`. Pentru installer trebuie să ai [Inno Setup 6](https://jrsoftware.org/isdl.php) instalat.

## Release

Versiunea se scrie într-un singur loc: `solar_evidenta/__init__.py` (`pyproject.toml` o citește de acolo).

```bash
# 1. schimbi __version__ în solar_evidenta/__init__.py, apoi:
git commit -am "Versiunea 0.3.0"
git tag v0.3.0
git push
git push origin v0.3.0
```

GitHub Actions rulează testele, construiește `.exe`-ul și installer-ul, apoi le publică în **Releases**.

### Actualizări automate

La pornire, aplicația instalată întreabă GitHub dacă există un release mai nou. Dacă da, propune
„Actualizează acum”: descarcă `SolarEvidenta-Setup-X.Y.Z.exe`, se închide, se actualizează și pornește
din nou (datele rămân). Merge doar dacă repository-ul e **public**. Verificarea se oprește din Setări;
manual: **Ajutor → Verifică actualizări…**. Codul e în `solar_evidenta/updater.py`.

> ⚠️ `.gitignore` exclude `*.db`, `*.xlsx` și `*.csv`. Excel-ul cu datele familiei și baza de date nu ajung pe GitHub, iar repo-ul poate fi și privat.

## Idei pentru mai târziu

- Citire directă din loggerul invertorului în rețeaua locală ([pysolarmanv5](https://github.com/jmccrohan/pysolarmanv5)), fără cloud.
- O poză cu factura, din care se completează câmpurile automat.
- Sincronizare automată la pornire sau zilnic.
- Prognoze: când se amortizează investiția.
