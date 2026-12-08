# CoinGlithc

## Језик

CoinGlithc је језик специфичан за домен за описивање и месечну симулацију
личног буџета. У датотеци `.budget` задају се рачуни, приходи, трошкови,
циљеви, дуговања и правила расподеле.

```text
budget "Moj budzet" {
    baseCurrency EUR
    account { "Tekuci" 1000 EUR }
    income "Plata" { amount 2000 EUR }
    expense categories { hrana }
    expense "Hrana" { amount 300 EUR category hrana }
}
```

## Покретање

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[lsp]"
.\.venv\Scripts\python.exe main.py validate examples/other/01-osnovni.budget
.\.venv\Scripts\python.exe main.py run examples/other/01-osnovni.budget `
  --start-date 2026-01-01 --months 3 --format html -o report.html
```

Извештај се чува у `report.html`. Подржани су формати `html` и `json`.

Примери коришћени у раду су у `examples/thesis`, остали буџети и њихови
извештаји у `examples/other`, а Ledger примери у `examples/ledger`.

## Интеграција са Ledger-ом

Ledger трансакција користи називе `expense:`, `income:`, `goal:` и `debt:`:

```text
2026/01/10 Nabavka
    expense:hrana  120 EUR
    account:Tekuci -120 EUR
```

Извоз и поређење плана са реализацијом покрећу се овако:

```powershell
ledger -f examples/ledger/01-osnovni/stvarno.ledger `
  -o examples/ledger/01-osnovni/stvarno.csv csv
.\.venv\Scripts\python.exe main.py compare `
  examples/ledger/01-osnovni/plan.budget `
  --actual examples/ledger/01-osnovni/stvarno.csv `
  --month 2026-01 --months 2 -o examples/ledger/reports/comparison.html
```

## Интеграција са Visual Studio Code-ом

1. Инсталирај пакет командом `python -m pip install -e ".[lsp]"`.
2. У Visual Studio Code-у изабери `Extensions` → `…` → `Install from VSIX…`.
3. Отвори `vscode-budgetdsl/budget-dsl-0.3.1.vsix`.
4. Отвори пројекат и `.budget` датотеку.
5. По потреби у подешавањима постави `budgetdsl.pythonPath`,
   `budgetdsl.startDate` и `budgetdsl.months`.
6. Из `Ctrl+Shift+P` покрени `Budget DSL: Open Preview`.

Екстензија даје бојење синтаксе, предлоге и поруке о грешкама. Модел се
приказује лево, а HTML извештај се паралелно отвара и освежава десно.
