"""The payment checks as pure functions: plain values in, findings out, no Frappe import.

Ported from the Odoo module (integrations/odoo_apps/clearbuild_payment_guard/rules.py), with the same rules,
adapted to what ERPNext records (Purchase Invoice, Payment Entry, Bank Account, Holiday List):

- ``duplicate_invoice``: another supplier invoice of the same supplier with the same reference (compared without
  spaces, punctuation, case or leading zeros, so "F-2026/0042" and "f2026 42" match), or with the same total
  and a invoice date a few days apart.
- ``unusual_amount``: a invoice well above what that supplier usually invoices (more than ``ratio`` times the median of
  its previous posted invoices, with at least ``min_history`` of them).
- ``bank_change``: a payment to a supplier bank account that was added or changed shortly before the payment,
  when the supplier had another account before. The usual pattern of supplier impersonation fraud.
- ``non_working_day``: a payment dated on a Saturday, a Sunday or a public holiday of the company calendar.

Nothing here blocks anything: a finding is a reason for a person to take a second look.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from statistics import median

RULES = ("duplicate_invoice", "unusual_amount", "bank_change", "non_working_day")
DEFAULTS = {
    "duplicate_days": 10,
    "unusual_ratio": 2.5,
    "unusual_min_history": 4,
    "bank_change_days": 30,
    "new_supplier_days": 60,
}
WEEKDAYS = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "es": ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"),
}


@dataclass(frozen=True)
class Invoice:
    id: str  # the document name (ERPNext names are strings)
    supplier: str
    ref: str
    date: date | None
    amount: float  # total in company currency, positive
    state: str = "posted"  # draft, posted or cancel (docstatus 0, 1 or 2)
    name: str = ""  # the Purchase Invoice name in ERPNext, for the texts


@dataclass(frozen=True)
class Finding:
    rule: str
    amount: float  # what is at stake
    facts: dict = field(default_factory=dict)  # the figures the reason is written from (JSON friendly)
    related: tuple[str, ...] = ()  # the other invoices the finding rests on


def normalize_ref(ref: str | None) -> str:
    """The supplier reference without spaces, punctuation, case or leading zeros in its numbers."""
    text = re.sub(r"\d+", lambda m: m.group().lstrip("0") or "0", (ref or "").upper())
    return re.sub(r"[\W_]+", "", text)


def _iso(day: date | None) -> str:
    return day.isoformat() if day else ""


def duplicate_invoices(
    invoice: Invoice, others: list[Invoice], days: int = DEFAULTS["duplicate_days"]
) -> list[Finding]:
    """Invoices of the same supplier that look like ``invoice``: same reference, or same total within ``days`` days."""
    found = []
    ref = normalize_ref(invoice.ref)
    for other in others:
        if other.id == invoice.id or other.supplier != invoice.supplier or other.state == "cancel":
            continue
        same_ref = bool(ref) and normalize_ref(other.ref) == ref
        gap = abs((invoice.date - other.date).days) if invoice.date and other.date else None
        same_amount = abs(invoice.amount - other.amount) < 0.005 and gap is not None and gap <= days
        if not (same_ref or same_amount):
            continue
        found.append(
            Finding(
                "duplicate_invoice",
                round(invoice.amount, 2),
                {
                    "kind": "same_ref" if same_ref else "same_amount",
                    "ref": invoice.ref or "",
                    "other_ref": other.ref or "",
                    "other": other.name or str(other.id),
                    "other_state": other.state,
                    "amount": round(invoice.amount, 2),
                    "other_amount": round(other.amount, 2),
                    "date": _iso(invoice.date),
                    "other_date": _iso(other.date),
                    "days": gap,
                },
                (other.id,),
            )
        )
    return found


STATE_BY_DOCSTATUS = {0: "draft", 1: "posted", 2: "cancel"}


def state_from_docstatus(docstatus: int | None) -> str:
    """ERPNext's docstatus (0 draft, 1 submitted, 2 cancelled) as the state the rules read."""
    return STATE_BY_DOCSTATUS.get(int(docstatus or 0), "draft")


def unusual_amount(
    invoice: Invoice,
    history: list[Invoice],
    ratio: float = DEFAULTS["unusual_ratio"],
    min_history: int = DEFAULTS["unusual_min_history"],
) -> Finding | None:
    """``invoice`` against the supplier's posted invoices dated before it."""
    if not invoice.date:
        return None
    before = [
        b
        for b in history
        if b.supplier == invoice.supplier
        and b.id != invoice.id
        and b.state == "posted"
        and b.date
        and b.date < invoice.date
    ]
    if len(before) < min_history:
        return None
    usual = median(b.amount for b in before)
    if usual <= 0 or invoice.amount <= ratio * usual:
        return None
    return Finding(
        "unusual_amount",
        round(invoice.amount - usual, 2),
        {
            "amount": round(invoice.amount, 2),
            "median": round(usual, 2),
            "n": len(before),
            "times": round(invoice.amount / usual, 2),
            "ratio": ratio,
        },
        tuple(b.id for b in before),
    )


def mask_account(number: str | None) -> str:
    """Only the last four characters of an account number."""
    clean = re.sub(r"\s+", "", number or "")
    return f"•••• {clean[-4:]}" if len(clean) > 4 else clean


def bank_change(
    payment_date: date,
    amount: float,
    account: str,
    account_since: date | None,
    had_previous_account: bool,
    previous_account: str = "",
    supplier_created: date | None = None,
    days: int = DEFAULTS["bank_change_days"],
    new_supplier_days: int = DEFAULTS["new_supplier_days"],
) -> Finding | None:
    """A payment to an account the supplier added or changed less than ``days`` days before the payment.

    ``account_since`` is the day the account was created or its number last changed. A supplier's first account
    is not a change, so ``had_previous_account`` has to be true.
    """
    if account_since is None or not had_previous_account:
        return None
    gap = (payment_date - account_since).days
    if gap < 0 or gap > days:
        return None
    supplier_age = (account_since - supplier_created).days if supplier_created else None
    return Finding(
        "bank_change",
        round(amount, 2),
        {
            "amount": round(amount, 2),
            "account": mask_account(account),
            "previous": mask_account(previous_account),
            "since": _iso(account_since),
            "payment_date": _iso(payment_date),
            "days": gap,
            "new_supplier": supplier_age is not None and 0 <= supplier_age <= new_supplier_days,
            "supplier_created": _iso(supplier_created),
            "supplier_age": supplier_age,
        },
    )


ACCOUNT_FIELDS = ("iban", "bank_account_no")  # Bank Account fields that hold the account number


def account_changes(version_data: str | dict | None, fields: tuple[str, ...] = ACCOUNT_FIELDS) -> list[tuple[str, str]]:
    """The (old, new) account numbers in one Frappe Version record of a Bank Account.

    A Version's ``data`` is JSON with a ``changed`` list of ``[fieldname, old, new]`` (Frappe's
    ``get_diff`` in frappe/core/doctype/version/version.py).
    """
    if not version_data:
        return []
    if isinstance(version_data, str):
        try:
            version_data = json.loads(version_data)
        except ValueError:
            return []
    found = []
    for row in version_data.get("changed") or []:
        if len(row) >= 3 and row[0] in fields and (row[1] or "") != (row[2] or ""):
            found.append((str(row[1] or ""), str(row[2] or "")))
    return found


def account_since(created: date | None, versions: list[tuple[date, str | dict | None]]) -> tuple[date | None, str]:
    """The day an account was created or its number last changed, and the number it had before.

    ``versions`` holds (day, Version data) pairs of the Bank Account. A change from an empty number is how an
    account gets its number after creation, so it counts as the account's start, not as a change.
    """
    since, previous = created, ""
    for day, data in sorted(versions, key=lambda v: v[0]):
        for old, _new in account_changes(data):
            if since is None or day >= since:
                since, previous = day, (old or previous)
    return since, previous


def holidays_from_rows(rows: list[tuple[date, str | None]]) -> dict[date, str]:
    """Holiday List rows (holiday_date, description) as day: name; the description is HTML in ERPNext."""
    out = {}
    for day, text in rows:
        if day:
            out[day] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()
    return out


def non_working_day(day: date, amount: float, holidays: dict[date, str] | None = None) -> Finding | None:
    """A payment dated on a weekend or on one of ``holidays`` (day: name)."""
    holiday = (holidays or {}).get(day)
    if day.weekday() < 5 and holiday is None:
        return None
    return Finding(
        "non_working_day",
        round(amount, 2),
        {"date": _iso(day), "weekday": day.weekday(), "holiday": holiday or "", "amount": round(amount, 2)},
    )


# Texts --------------------------------------------------------------------------------------------------------


def money(value: float, currency: str = "EUR", lang: str = "en") -> str:
    text = f"{value:,.2f}"
    if lang == "es":
        text = text.replace(",", "X").replace(".", ",").replace("X", ".")
        return f"{text} {currency}"
    return f"{text} {currency}"


def _d(iso: str, lang: str) -> str:
    if not iso:
        return "?"
    day = date.fromisoformat(iso)
    return day.strftime("%d/%m/%Y") if lang == "es" else day.strftime("%Y-%m-%d")


def _times(value: float, lang: str) -> str:
    text = f"{value:.1f}".removesuffix(".0")
    return text.replace(".", ",") if lang == "es" else text


def reason(rule: str, facts: dict, lang: str = "en", currency: str = "EUR", supplier: str = "") -> str:
    """Why the check is there, with its figures, in English or Spanish (``lang`` "es" or starting with "es_")."""
    lang = "es" if (lang or "").startswith("es") else "en"
    es = lang == "es"
    f = facts

    def m(value):
        return money(value, currency, lang)

    who = supplier or ("el proveedor" if es else "the supplier")
    if rule == "duplicate_invoice":
        state = ""
        if f.get("other_state") == "draft":
            state = " (en borrador)" if es else " (draft)"
        if f.get("kind") == "same_ref":
            if es:
                return (
                    f"La referencia «{f['ref']}» coincide con la de la factura {f['other']}{state} de {who} "
                    f"(«{f['other_ref']}», {m(f['other_amount'])}, {_d(f['other_date'], lang)}). "
                    "Puede ser la misma factura registrada dos veces."
                )
            return (
                f'Reference "{f["ref"]}" matches invoice {f["other"]}{state} from {who} '
                f'("{f["other_ref"]}", {m(f["other_amount"])}, {_d(f["other_date"], lang)}). '
                "It may be the same invoice recorded twice."
            )
        if es:
            return (
                f"Mismo importe ({m(f['amount'])}) que la factura {f['other']}{state} de {who}, con {f['days']} días "
                f"de diferencia ({_d(f['date'], lang)} y {_d(f['other_date'], lang)}) y otra referencia. "
                "Puede ser la misma factura con otro número."
            )
        return (
            f"Same total ({m(f['amount'])}) as invoice {f['other']}{state} from {who}, {f['days']} days apart "
            f"({_d(f['date'], lang)} and {_d(f['other_date'], lang)}), with another reference. "
            "It may be the same invoice under another number."
        )
    if rule == "unusual_amount":
        times, limit = _times(f["times"], lang), _times(float(f["ratio"]), lang)
        if es:
            return (
                f"La factura es de {m(f['amount'])}, {times} veces la mediana de las {f['n']} facturas anteriores "
                f"de {who} ({m(f['median'])}). El límite es {limit} veces."
            )
        return (
            f"The invoice is {m(f['amount'])}, {times} times the median of {who}'s {f['n']} previous invoices "
            f"({m(f['median'])}). The limit is {limit} times."
        )
    if rule == "bank_change":
        previous = f.get("previous") or ""
        if es:
            gap = "el mismo día del pago" if f["days"] == 0 else f"{f['days']} días antes del pago"
            if f["days"] == 1:
                gap = "el día antes del pago"
            text = (
                f"El pago de {m(f['amount'])} va a la cuenta {f['account']} de {who}, añadida o cambiada el "
                f"{_d(f['since'], lang)}, {gap}"
            )
            text += f" (antes: {previous})." if previous else "."
            if f.get("new_supplier"):
                text += f" Además, el proveedor se dio de alta el {_d(f['supplier_created'], lang)}."
            return text + " Conviene confirmar el cambio por teléfono con un contacto conocido."
        gap = {0: "the same day as the payment", 1: "the day before the payment"}.get(
            f["days"], f"{f['days']} days before the payment"
        )
        text = (
            f"The payment of {m(f['amount'])} goes to {who}'s account {f['account']}, added or changed on "
            f"{_d(f['since'], lang)}, {gap}"
        )
        text += f" (before: {previous})." if previous else "."
        if f.get("new_supplier"):
            text += f" The supplier itself was created on {_d(f['supplier_created'], lang)}."
        return text + " The change is worth confirming by phone with a known contact."
    if rule == "non_working_day":
        when = f["holiday"] and (f"festivo: {f['holiday']}" if es else f"a holiday: {f['holiday']}")
        when = when or WEEKDAYS[lang][f["weekday"]]
        if es:
            return (
                f"El pago de {m(f['amount'])} está fechado el {_d(f['date'], lang)}, {when}. "
                "Pocas veces es un error, pero es de los que más merecen una segunda mirada."
            )
        return (
            f"The payment of {m(f['amount'])} is dated {_d(f['date'], lang)}, {when}. "
            "Rarely wrong, but among the payments that most deserve a second look."
        )
    raise ValueError(rule)
