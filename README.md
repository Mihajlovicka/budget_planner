# Budget DSL

Primer jezika za planiranje i mesečnu simulaciju ličnog budžeta:

```text
budget "01 - Osnovni mesecni budzet" {
    baseCurrency EUR
    account {
        "Tekuci" 0 EUR
        "Rezerva" 500 EUR savings
    }
    income "Plata" {
        amount 2000 EUR
        schedule { for 3 months }
    }
    expense categories { stanovanje, hrana }
    expense "Kirija" {
        amount 700 EUR
        priority must pay
        category stanovanje
    }
    expense "Hrana" {
        amount 300 EUR
        priority high
        category hrana
    }
    goal "Putovanje" { amount 900 EUR payment 300 EUR }
    debt "Telefon" {
        amount 600 EUR
        payment 200 EUR
        priority high
    }
}
```

Primer je sačuvan u [examples/01-osnovni.budget](examples/01-osnovni.budget).
Obrada za tri meseca pokreće se komandom:

```sh
python main.py run examples/01-osnovni.budget --start-date 2026-01-01 --months 3
```

Sažetak dobijenog rezultata, sa iznosima u EUR:

| Mesec | Prihodi | Troškovi | Ukupno stanje računa na kraju meseca |
|---|---:|---:|---:|
| 1 | 2000.00 | 1000.00 | 1000.00 |
| 2 | 2000.00 | 1000.00 | 1500.00 |
| 3 | 2000.00 | 1000.00 | 2000.00 |

Svakog meseca izdvaja se i 300 EUR za putovanje i 200 EUR za otplatu telefona.
Na kraju trećeg meseca cilj od 900 EUR je ostvaren, a dug od 600 EUR otplaćen.
Na tekućem računu ostaje 1500 EUR, dok rezerva zadržava početnih 500 EUR.
