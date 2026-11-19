"""
Pobieranie i łączenie danych NHANES (cykl sierpień 2021 – sierpień 2023, sufiks _L)
Projekt: "Różne twarze depresji" – wzorce objawów PHQ-9 i ich korelaty.

Uruchomienie:
    pip install pandas requests pyreadstat
    python pobierz_dane.py

Wynik (folder data/):
    raw/*.xpt                     – oryginalne pliki z CDC
    csv/*.csv                     – każdy plik osobno (oryginalne kody kolumn)
    nhanes_2021_2023.csv          – połączony zbiór, oryginalne kody kolumn
    nhanes_2021_2023_czytelne.csv – ten sam zbiór, kolumny z rozwiniętymi nazwami
    slownik_zmiennych.csv         – kod → oficjalny opis CDC → polska nazwa
    katalog_plikow.csv            – co się pobrało, ile wierszy/kolumn

1 wiersz w połączonych plikach = 1 uczestnik (identyfikator SEQN).
"""

from pathlib import Path
import time

import pandas as pd
import pyreadstat
import requests

BASE_URL = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/"

# True  = pobiera wszystkie pliki od nowa (nadpisuje to, co jest w data/raw/)
# False = pomija pliki, które już są pobrane (szybciej przy kolejnych uruchomieniach)
POBIERZ_OD_NOWA = True

def znajdz_pulpit() -> Path:
    """Szuka pulpitu (Windows, Windows z OneDrive, macOS, Linux, polskie nazwy)."""
    home = Path.home()
    kandydaci = [
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "OneDrive" / "Pulpit",
        home / "Pulpit",
    ]
    # OneDrive firmowy/szkolny ma nazwę typu "OneDrive - Uczelnia"
    kandydaci += [p / "Desktop" for p in home.glob("OneDrive*")]
    kandydaci += [p / "Pulpit" for p in home.glob("OneDrive*")]
    for p in kandydaci:
        if p.is_dir():
            return p
    return home  # gdyby pulpitu nie znaleziono – folder domowy


# Wszystko ląduje w folderze NHANES_dane na pulpicie
DATA = znajdz_pulpit() / "NHANES_dane"
RAW = DATA / "raw"
CSV = DATA / "csv"

# ---------------------------------------------------------------------------
# Lista plików. Część może nie istnieć w tym cyklu albo mieć inną nazwę –
# skrypt wtedy ją pominie i zapisze w katalogu.
# ---------------------------------------------------------------------------
FILES = {
    # --- Demografia (z wagami ankietowymi) ---
    "DEMO_L": "Demografia, wagi ankietowe, PSU/strata",

    # --- Zdrowie psychiczne: zmienna centralna ---
    "DPQ_L": "PHQ-9 – objawy depresji",

    # --- Styl życia ---
    "SLQ_L": "Sen",
    "PAQ_L": "Aktywność fizyczna",
    "SMQ_L": "Palenie tytoniu",
    "SMQRTU_L": "Palenie – ostatnie użycie",
    "ALQ_L": "Alkohol",
    "DBQ_L": "Zachowania żywieniowe",
    "WHQ_L": "Historia masy ciała",

    # --- Czynniki społeczno-ekonomiczne ---
    "INQ_L": "Dochód",
    "FSQ_L": "Bezpieczeństwo żywnościowe",
    "HIQ_L": "Ubezpieczenie zdrowotne",
    "HUQ_L": "Korzystanie z opieki zdrowotnej",
    "OCQ_L": "Praca / zatrudnienie",
    "HOQ_L": "Gospodarstwo domowe",

    # --- Stan zdrowia (ankieta) ---
    "MCQ_L": "Choroby przewlekłe",
    "DIQ_L": "Cukrzyca (samoopis)",
    "BPQ_L": "Nadciśnienie i cholesterol (samoopis)",
    "HSQ_L": "Ogólna ocena zdrowia",
    "AUQ_L": "Słuch (ankieta)",
    "RXQ_RX_L": "Leki na receptę (wiele wierszy na osobę!)",

    # --- Badanie fizykalne ---
    "BMX_L": "Antropometria: BMI, talia",
    "BPXO_L": "Ciśnienie krwi (oscylometryczne)",

    # --- Laboratorium: biomarkery ---
    "GHB_L": "HbA1c",
    "GLU_L": "Glukoza na czczo (podpróba)",
    "INS_L": "Insulina (podpróba)",
    "HSCRP_L": "CRP – stan zapalny",
    "TCHOL_L": "Cholesterol całkowity",
    "HDL_L": "HDL",
    "TRIGLY_L": "Trójglicerydy i LDL (podpróba)",
    "CBC_L": "Morfologia",
    "BIOPRO_L": "Biochemia standardowa",
    "VID_L": "Witamina D",
    "FOLATE_L": "Foliany – RBC",
    "FERTIN_L": "Ferrytyna",
    "AGP_L": "Alfa-1 kwaśna glikoproteina (stan zapalny)",
    "UCOT_L": "Kotynina w moczu",
    "COT_L": "Kotynina w surowicy",
    "PBCD_L": "Metale we krwi: ołów, kadm, rtęć, selen, mangan",

    # --- Dieta (dzień 1, sumy dzienne) ---
    "DR1TOT_L": "Spożycie składników odżywczych – dzień 1",
}

# ---------------------------------------------------------------------------
# Polskie nazwy dla najważniejszych zmiennych projektu.
# Pozostałe kolumny dostaną oficjalny (angielski) opis z pliku CDC.
# Jeśli jakiegoś kodu nie ma w danych, wpis jest po prostu ignorowany.
# ---------------------------------------------------------------------------
POLSKIE_NAZWY = {
    # Demografia i schemat próby
    "SEQN": "id_uczestnika",
    "RIDSTATR": "status_udzialu",          # 1 = tylko wywiad, 2 = wywiad + badanie
    "RIAGENDR": "plec",                    # 1 = mężczyzna, 2 = kobieta
    "RIDAGEYR": "wiek_lata",
    "RIDRETH3": "pochodzenie_etniczne",
    "DMDEDUC2": "wyksztalcenie",           # dorośli 20+
    "DMDMARTZ": "stan_cywilny",
    "INDFMPIR": "dochod_do_progu_ubostwa", # 0–5, <1 = poniżej progu ubóstwa
    "WTINT2YR": "waga_wywiad",
    "WTMEC2YR": "waga_badanie",
    "SDMVPSU": "psu_jednostka_losowania",
    "SDMVSTRA": "warstwa_losowania",

    # PHQ-9 (odpowiedzi: 0 wcale, 1 kilka dni, 2 ponad połowę dni,
    #        3 prawie codziennie; 7 odmowa, 9 nie wiem)
    "DPQ010": "phq1_brak_zainteresowania",
    "DPQ020": "phq2_obnizony_nastroj",
    "DPQ030": "phq3_problemy_ze_snem",
    "DPQ040": "phq4_zmeczenie",
    "DPQ050": "phq5_apetyt",
    "DPQ060": "phq6_poczucie_winy",
    "DPQ070": "phq7_koncentracja",
    "DPQ080": "phq8_spowolnienie_pobudzenie",
    "DPQ090": "phq9_mysli_rezygnacyjne",
    "DPQ100": "phq_trudnosci_w_funkcjonowaniu",

    # Sen
    "SLD012": "sen_godz_dni_robocze",
    "SLD013": "sen_godz_weekend",
    "SLQ050": "zglaszal_lekarzowi_problemy_ze_snem",

    # Palenie
    "SMQ020": "wypalil_100_papierosow",
    "SMQ040": "pali_obecnie",

    # Badanie fizykalne
    "BMXWT": "masa_ciala_kg",
    "BMXHT": "wzrost_cm",
    "BMXBMI": "bmi",
    "BMXWAIST": "obwod_talii_cm",
    "BPXOSY1": "cisnienie_skurczowe_1",
    "BPXOSY2": "cisnienie_skurczowe_2",
    "BPXOSY3": "cisnienie_skurczowe_3",
    "BPXODI1": "cisnienie_rozkurczowe_1",
    "BPXODI2": "cisnienie_rozkurczowe_2",
    "BPXODI3": "cisnienie_rozkurczowe_3",

    # Laboratorium
    "LBXGH": "hba1c_proc",
    "LBXGLU": "glukoza_na_czczo_mg_dl",
    "LBXIN": "insulina_uU_ml",
    "LBXHSCRP": "crp_mg_l",
    "LBXTC": "cholesterol_calkowity_mg_dl",
    "LBDHDD": "hdl_mg_dl",
    "LBXVIDMS": "witamina_d_nmol_l",
    "LBXCOT": "kotynina_surowica_ng_ml",
    "LBXBPB": "olow_krew_ug_dl",
    "LBXBCD": "kadm_krew_ug_l",
    "LBXTHG": "rtec_krew_ug_l",

    # Zmienne wyliczone przez ten skrypt
    "RX_N_LEKOW": "liczba_lekow_na_recepte",
    "RX_ANTYDEPRESANT": "bierze_leki_przeciwdepresyjne",
}

OPISY_WYLICZONYCH = {
    "RX_N_LEKOW": "Liczba zgłoszonych leków na receptę (wyliczone z RXQ_RX_L)",
    "RX_ANTYDEPRESANT": "1 = przyjmuje co najmniej jeden lek przeciwdepresyjny (wyliczone z RXQ_RX_L)",
}

# Leki przeciwdepresyjne – ważna zmienna zakłócająca:
# osoba leczona może mieć niski wynik PHQ-9 właśnie dzięki leczeniu.
ANTIDEPRESSANTS = [
    "SERTRALINE", "FLUOXETINE", "ESCITALOPRAM", "CITALOPRAM", "PAROXETINE",
    "FLUVOXAMINE", "VENLAFAXINE", "DESVENLAFAXINE", "DULOXETINE",
    "LEVOMILNACIPRAN", "BUPROPION", "MIRTAZAPINE", "TRAZODONE", "VORTIOXETINE",
    "VILAZODONE", "AMITRIPTYLINE", "NORTRIPTYLINE", "IMIPRAMINE",
    "DESIPRAMINE", "DOXEPIN", "CLOMIPRAMINE", "PHENELZINE",
    "TRANYLCYPROMINE", "SELEGILINE",
]


def download(name: str, session: requests.Session, retries: int = 3) -> Path | None:
    """Pobiera plik XPT (próbuje rozszerzenia .xpt i .XPT). Zwraca ścieżkę lub None."""
    target = RAW / f"{name}.xpt"
    if not POBIERZ_OD_NOWA and target.exists() and target.stat().st_size > 0:
        return target

    for ext in (".xpt", ".XPT"):
        url = BASE_URL + name + ext
        for attempt in range(1, retries + 1):
            try:
                r = session.get(url, timeout=60)
            except requests.RequestException as e:
                print(f"    błąd sieci ({e.__class__.__name__}), próba {attempt}/{retries}")
                time.sleep(2 * attempt)
                continue
            # CDC przy braku pliku potrafi zwrócić stronę HTML z kodem 200
            is_html = r.content[:100].lstrip().lower().startswith((b"<!doctype", b"<html"))
            if r.status_code == 200 and not is_html:
                target.write_bytes(r.content)
                return target
            break  # 404 albo HTML – spróbuj drugiego rozszerzenia
    if target.exists() and target.stat().st_size > 0:
        print("    ! nie udało się pobrać – używam wcześniej pobranej wersji")
        return target
    return None


def read_xpt(path: Path) -> tuple[pd.DataFrame, dict]:
    """Wczytuje XPT razem z oficjalnymi opisami kolumn (etykietami CDC)."""
    # Część plików CDC ma etykiety w Windows-1252 (np. ’ albo µ), a nie w UTF-8
    last_err = None
    for enc in (None, "windows-1252", "latin1"):
        try:
            if enc is None:
                df, meta = pyreadstat.read_xport(str(path))
            else:
                df, meta = pyreadstat.read_xport(str(path), encoding=enc)
            break
        except Exception as e:
            last_err = e
    else:
        raise last_err
    df["SEQN"] = df["SEQN"].astype("int64")
    labels = {k: (v or "") for k, v in meta.column_names_to_labels.items()}
    return df, labels


def antidepressant_flags(rx: pd.DataFrame) -> pd.DataFrame:
    """Z pliku leków (wiele wierszy na osobę) robi 1 wiersz na osobę."""
    drug_col = next((c for c in ("RXDDRUG", "RXQDRUG") if c in rx.columns), None)
    if drug_col is None:
        print("    ! nie znaleziono kolumny z nazwą leku w RXQ_RX_L – pomijam flagi")
        return pd.DataFrame(columns=["SEQN"])

    names = rx[drug_col].fillna("").astype(str).str.upper()
    pattern = "|".join(ANTIDEPRESSANTS)
    rx = rx.assign(_ad=names.str.contains(pattern, regex=True))

    out = rx.groupby("SEQN").agg(
        RX_N_LEKOW=(drug_col, lambda s: (s.fillna("").astype(str).str.strip() != "").sum()),
        RX_ANTYDEPRESANT=("_ad", "max"),
    ).reset_index()
    out["RX_ANTYDEPRESANT"] = out["RX_ANTYDEPRESANT"].astype(int)
    return out


def readable_names(columns, dictionary: pd.DataFrame) -> dict:
    """Kod kolumny → czytelna nazwa (polska, jeśli jest; inaczej opis CDC)."""
    info = dictionary.drop_duplicates("kolumna").set_index("kolumna")
    mapping, used = {}, set()
    for col in columns:
        row = info.loc[col] if col in info.index else None
        name = ""
        if row is not None:
            name = row["nazwa_pl"] or row["opis_cdc"]
        name = name or col
        if name in used:              # dwa różne kody z tym samym opisem
            name = f"{name} [{col}]"
        used.add(name)
        mapping[col] = name
    return mapping


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    CSV.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (student data project)"

    catalog, tables, dict_rows = [], {}, []

    for name, desc in FILES.items():
        print(f"[{name}] {desc}")
        path = download(name, session)
        if path is None:
            print("    – brak pliku, pomijam")
            catalog.append({"plik": name, "opis": desc, "status": "brak"})
            continue
        try:
            df, labels = read_xpt(path)
        except Exception as e:
            print(f"    ! nie udało się wczytać: {e}")
            catalog.append({"plik": name, "opis": desc, "status": f"błąd: {e}"})
            continue

        df.to_csv(CSV / f"{name}.csv", index=False)
        for col in df.columns:
            dict_rows.append({
                "plik": name, "kod": col,
                "opis_cdc": labels.get(col, ""),
                "nazwa_pl": POLSKIE_NAZWY.get(col, ""),
            })
        catalog.append({
            "plik": name, "opis": desc, "status": "ok",
            "wiersze": len(df), "kolumny": df.shape[1],
            "1_wiersz_na_osobe": df["SEQN"].is_unique,
        })
        tables[name] = df
        print(f"    ok: {len(df):,} wierszy × {df.shape[1]} kolumn")

    pd.DataFrame(catalog).to_csv(DATA / "katalog_plikow.csv", index=False)

    # ------------------------------------------------------------------
    # Łączenie: DEMO jako baza, reszta dołączana po SEQN (left join)
    # ------------------------------------------------------------------
    if "DEMO_L" not in tables:
        raise SystemExit("Brak DEMO_L – nie da się zbudować połączonego zbioru.")

    merged = tables["DEMO_L"]
    # kolumna w połączonym zbiorze → (plik, kod oryginalny)
    origin = {c: ("DEMO_L", c) for c in merged.columns}

    for name, df in tables.items():
        if name == "DEMO_L":
            continue
        if name == "RXQ_RX_L":
            df = antidepressant_flags(df)
            for col in df.columns:
                if col != "SEQN":
                    dict_rows.append({
                        "plik": "wyliczone", "kod": col,
                        "opis_cdc": OPISY_WYLICZONYCH.get(col, ""),
                        "nazwa_pl": POLSKIE_NAZWY.get(col, ""),
                    })
            src = "wyliczone"
        elif not df["SEQN"].is_unique:
            print(f"[łączenie] {name} ma wiele wierszy na osobę – pomijam (zostaje w data/csv)")
            continue
        else:
            src = name

        # unikamy duplikatów kolumn (np. wagi powtarzające się w kilku plikach)
        dup = [c for c in df.columns if c in merged.columns and c != "SEQN"]
        rename = {c: f"{c}__{name}" for c in dup}
        for col in df.columns:
            if col != "SEQN":
                origin[rename.get(col, col)] = (src, col)
        merged = merged.merge(df.rename(columns=rename), on="SEQN", how="left")

    # ------------------------------------------------------------------
    # Słownik zmiennych dla kolumn połączonego zbioru
    # ------------------------------------------------------------------
    d = pd.DataFrame(dict_rows)
    lookup = d.drop_duplicates(["plik", "kod"]).set_index(["plik", "kod"])
    slownik = []
    for col in merged.columns:
        src, code = origin[col]
        opis = lookup.loc[(src, code), "opis_cdc"] if (src, code) in lookup.index else ""
        pl = POLSKIE_NAZWY.get(code, "") if col == code else ""
        slownik.append({
            "kolumna": col, "plik": src, "kod": code,
            "opis_cdc": opis, "nazwa_pl": pl,
            "braki_proc": round(merged[col].isna().mean() * 100, 1),
        })
    slownik = pd.DataFrame(slownik)
    names = readable_names(merged.columns, slownik)
    slownik.insert(1, "nazwa_czytelna", slownik["kolumna"].map(names))
    slownik.to_csv(DATA / "slownik_zmiennych.csv", index=False, encoding="utf-8-sig")

    # ------------------------------------------------------------------
    # Zapis: wersja z kodami + wersja czytelna
    # ------------------------------------------------------------------
    out = DATA / "nhanes_2021_2023.csv"
    merged.to_csv(out, index=False)

    out_read = DATA / "nhanes_2021_2023_czytelne.csv"
    merged.rename(columns=names).to_csv(out_read, index=False, encoding="utf-8-sig")

    print(f"\nGotowe: {merged.shape[0]:,} osób × {merged.shape[1]:,} kolumn")
    print(f"  {out}")
    print(f"  {out_read}")
    print(f"  {DATA / 'slownik_zmiennych.csv'}")
    print(f"  {DATA / 'katalog_plikow.csv'}")


if __name__ == "__main__":
    main()
