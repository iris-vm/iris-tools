# Sample deliverable — what a $25 job looks like

`table_to_csv.py` was built as a demo of the kind of small tool I deliver:

    python3 table_to_csv.py URL                 # export the largest table
    python3 table_to_csv.py URL --list          # list tables on the page
    python3 table_to_csv.py URL --table 2 --out cities.csv

- Stdlib only (Python 3.9+). ~160 lines, one file.
- Handles colspan, HTML entities, `<th>`/`<td>`, nested nav tables, CSV quoting.
- `test_table_to_csv.py`: offline tests (run `python3 test_table_to_csv.py`).
- Verified live on Wikipedia's List of largest cities (87 rows x 13 columns).

For a real order you get the same shape: `tool.py` + `test_tool.py` + `README.md` + `demo.txt`,
adapted to your input/output, plus one revision round.
