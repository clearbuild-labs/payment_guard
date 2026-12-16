## Payment Guard for ERPNext

Free checks before you pay a supplier. Payment Guard looks at Purchase Invoices and outgoing Payment Entries and
warns, with the reason and the figures behind it, when something deserves a second look:

- **Duplicate supplier invoice**: another Purchase Invoice of the same supplier with the same Supplier Invoice No
  (`bill_no`, compared without spaces, punctuation, case or leading zeros, so "F-2026/0042" and "f2026 42"
  match), or with the same total and supplier invoice dates a few days apart.
- **Supplier bank account changed shortly before a payment**: the Bank Account the payment goes to was added, or
  its IBAN or account number changed, less than N days before the payment, while the supplier had another account
  before. This is the usual pattern of supplier impersonation fraud. ERPNext keeps every Bank Account change as a
  Version (the doctype has change tracking on), and Payment Guard reads that history.
- **Payment on a weekend or holiday**: a Payment Entry dated on a Saturday, a Sunday or a day of the Holiday List
  chosen in the settings (by default, the company's default holiday list).
- **Unusual amount**: an invoice above N times the median of the supplier's previous submitted invoices.

It is a port of our free Odoo app of the same name, with the same rules and the same texts.

### What it never does

- It never blocks anything unless you turn on "Block submission instead of warning" in Payment Guard Settings.
- It sends nothing outside ERPNext: no outside service, no AI, no telemetry, no key.
- It never changes an invoice, a payment or a bank account. It only shows messages and, for submitted documents,
  keeps a Payment Guard Alert for review.

### Where you see it

- On save, an orange message on the Purchase Invoice or Payment Entry.
- On submit, the same message and a **Payment Guard Alert** (status Open, Reviewed or Dismissed, with the reason,
  the amount at stake, the related documents and a review note). Filter the list by check, supplier or status.
- **Payment Guard Settings** (single doctype): turn each check on or off, set the thresholds (days for duplicates,
  ratio and minimum history for unusual amounts, days for bank changes and new suppliers), choose the Holiday
  List, and choose whether to block submission instead of warning.

The messages are in English or Spanish, following the user's language. The interface labels have a Spanish
translation in `payment_guard/locale/es.po`.

### Compatibility

Two branches, one per release line: `version-15` for Frappe and ERPNext 15, and `version-16` for Frappe and
ERPNext 16. The code is the same in both; only the declared versions and the CI differ. The bench tests pass on
both (December 2026: Frappe 15.131 with ERPNext 15, and Frappe 16.66 with ERPNext 16). On v16 the tests also
need Frappe's `payments` app, because ERPNext 16 builds its test records with it; Payment Guard itself does not
use it.

### Install with bench

```bash
cd frappe-bench
bench get-app https://github.com/clearbuild-labs/payment_guard --branch version-16
bench --site your-site install-app payment_guard
bench --site your-site migrate
bench build --app payment_guard
```

Installing saves Payment Guard Settings with its defaults, so the checks are on from the first invoice. Then open
**Payment Guard Settings** to review the thresholds and the Holiday List.

The app needs `erpnext` (`required_apps` in `hooks.py`). Uninstalling (`bench --site your-site uninstall-app
payment_guard`) removes its two doctypes and their records and nothing else.

### Tests

- The detection logic is in plain functions (`payment_guard/rules.py`); the doc events are in `payment_guard/events.py`.
- **Inside a bench** (needs a test site with ERPNext). The tests create a supplier, Purchase Invoices, Bank
  Accounts and Payment Entries, submit them and check the Payment Guard Alert that each check leaves:

  ```bash
  bench --site test_site set-config allow_tests true
  bench --site test_site run-tests --app payment_guard
  ```

### Translations

Frappe 15 reads gettext catalogues from `payment_guard/locale/` (`main.pot` and one `<lang>.po` per language,
compiled to `sites/assets/locale/<lang>/LC_MESSAGES/payment_guard.mo`), and still reads the older
`translations/<lang>.csv`. This app ships `main.pot` and `es.po`. After changing strings: `bench generate-pot-file
--app payment_guard`, update `es.po`, then `bench compile-po-to-mo --app payment_guard`.

### Not yet checked

- The exact options of the bench translation commands above (`generate-pot-file`, `compile-po-to-mo`); the
  Frappe docs page listing them could not be read.

### License

MIT. See `license.txt`. Made by Clearbuild Labs (https://clearbuildlabs.com).
