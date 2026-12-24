#!/usr/bin/env python3
"""Tests for table_to_csv.py (run: python3 test_table_to_csv.py)."""
import contextlib, io
import table_to_csv as t

HTML = """<html><body><nav><table><tr><td>menu</td></tr></table></nav>
<table><tr><th>City</th><th>Population</th></tr>
<tr><td>Oslo</td><td>709,000</td></tr>
<tr><td>Bergen &amp; omegn</td><td>285,000</td></tr></table>
<table><tr><th colspan="2">Numbers</th></tr><tr><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></table>
</body></html>"""

def run(argv):
    t.fetch = lambda url, **kw: HTML          # offline fixture
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert t.main(argv) == 0
    return out.getvalue()

def main():
    assert len(t.extract_tables(HTML)) == 3
    assert run(["x"]).splitlines() == ['City,Population', 'Oslo,"709,000"', 'Bergen & omegn,"285,000"']
    assert run(["x", "--table", "3"]).splitlines() == ["Numbers,", "1,2", "3,4"]
    listing = run(["x", "--list"]).splitlines()
    assert len(listing) == 3 and listing[1].startswith("2: 3x2"), listing
    print("PASS table_to_csv: 3 tables, default=largest, entities, colspan, --list")

if __name__ == "__main__":
    main()
