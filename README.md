# Różne twarze depresji – NHANES 2021–2023

Analiza wzorców objawów depresji (PHQ-9) i ich korelatów na danych
[NHANES](https://wwwn.cdc.gov/nchs/nhanes/) z cyklu sierpień 2021 – sierpień 2023 (pliki z sufiksem `_L`).

## Zawartość

| plik | opis |
|---|---|
| `pobierz_dane.py` | pobiera pliki XPT z CDC, łączy je po `SEQN` i zapisuje CSV (z kodami CDC i z czytelnymi nazwami) oraz słownik zmiennych |
| `NHANES_depresja.ipynb` | notatnik z analizą |

## Etapy analizy w notatniku

1. **Wczytanie danych** – połączony zbiór, 1 wiersz = 1 uczestnik.
2. **Zmienna objaśniana** – sumaryczny wynik PHQ-9 (0–27), liczony tylko dla osób z kompletem 9 odpowiedzi (kody 7/9 = brak).
3. **Wstępna selekcja** – korelacja Spearmana z wynikiem PHQ-9 (próg |r| ≥ 0,10).
4. **Interakcje** – test, czy słabo skorelowana zmienna staje się istotna w połączeniu z inną (regresja z członem interakcji, korekta FDR).
5. **Gradient boosting** – permutacyjna ważność zmiennych; przywraca zmienne działające nieliniowo lub przez interakcje.
6. **Porządkowanie** – usunięcie zmiennych z > 50% braków, nadmiarowych (|r| ≥ 0,8), kodów komentarzy laboratorium.
7. **Imputacja braków** – zamiana kodów „odmowa / nie wiem” na braki, imputacja wielokrotna (MICE, 5 zbiorów).

## Uruchomienie

```bash
pip install pandas numpy scipy scikit-learn pyreadstat requests missingno
python pobierz_dane.py
```

Skrypt zapisuje dane w folderze `NHANES_dane` na pulpicie. Następnie uruchom notatnik od góry.

Dane nie są częścią repozytorium – można je zawsze odtworzyć skryptem.
