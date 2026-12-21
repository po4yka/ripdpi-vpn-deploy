"""Secrets schema errors that bind a document as it is now.

A device operation record keeps each host document as it was written. The
XHTTP path minimum binds the current path only, so a record written before the
minimum existed does not make its document unwritable.
"""
from __future__ import annotations


def stored_path_minimum(error) -> bool:
    path = list(error.absolute_path)
    return error.validator == "minLength" and path[:1] == ["device_operations"] and path[-2:] == ["xray", "xhttp_path"]


def current_errors(validator, document) -> list:
    return [error for error in validator.iter_errors(document) if not stored_path_minimum(error)]
