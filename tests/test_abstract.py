"""Tests for reconstruct_abstract pure function."""

import pytest
from app.clients.openalex import reconstruct_abstract


def test_reconstruct_abstract_none_and_empty():
    assert reconstruct_abstract(None) is None
    assert reconstruct_abstract({}) is None


def test_reconstruct_abstract_ordered():
    inv_index = {
        "Deep": [0],
        "learning": [1],
        "in": [2],
        "biology": [3],
    }
    assert reconstruct_abstract(inv_index) == "Deep learning in biology"


def test_reconstruct_abstract_out_of_order():
    inv_index = {
        "biology": [3],
        "Deep": [0],
        "in": [2],
        "learning": [1],
    }
    assert reconstruct_abstract(inv_index) == "Deep learning in biology"


def test_reconstruct_abstract_repeated_tokens():
    inv_index = {
        "To": [0],
        "be": [1, 3],
        "or": [2],
        "not": [4],
        "to": [5],
    }
    assert reconstruct_abstract(inv_index) == "To be or be not to"


def test_reconstruct_abstract_empty_positions():
    inv_index = {
        "Word": [],
        "Valid": [0],
    }
    assert reconstruct_abstract(inv_index) == "Valid"
