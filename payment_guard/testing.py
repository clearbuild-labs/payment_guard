# Copyright (c) 2026, Clearbuild Labs and contributors
# For license information, please see license.txt
"""Test setup for `bench run-tests --app payment_guard`.

Frappe only runs this app's own before_tests hook, so the ERPNext data the tests need (a company with its default
accounts, a fiscal year, warehouse types) is created here with ERPNext's own helpers, which moved between versions.
"""

import importlib


def before_tests():
    try:
        # ERPNext 15: runs the setup wizard and creates a company and its fiscal year.
        from erpnext.setup.utils import before_tests as erpnext_before_tests
    except ImportError:
        # ERPNext 16: importing the test bootstrap module creates the standard test records.
        importlib.import_module("erpnext.tests.bootstrap_test_data")
    else:
        erpnext_before_tests()
