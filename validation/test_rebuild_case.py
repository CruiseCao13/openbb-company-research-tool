"""Synthetic rejection tests; these are not financial observations."""
import importlib.util
import json
from pathlib import Path
import tempfile
import pytest

from research.data.rebuild_case import run

spec = importlib.util.spec_from_file_location('extract_issuer', Path(__file__).parents[1] / 'scripts/research_runtime/extract_issuer.py')
extractor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extractor)


def test_200_html_challenge_cannot_be_a_disclosure(tmp_path):
    (tmp_path / 'issuer-2020.html').write_text('<html>verification required</html>')
    with pytest.raises(ValueError, match='source hash mismatch'):
        extractor.extract(tmp_path)


def test_normalized_facts_need_frozen_digest(tmp_path):
    (tmp_path / 'normalized.json').write_text(json.dumps({'prior': []}))
    with pytest.raises(ValueError, match='normalized release mismatch'):
        run(tmp_path, tmp_path.parent / (tmp_path.name + '-result'))


def test_output_must_be_fresh(tmp_path):
    with pytest.raises(ValueError, match='fresh private output'):
        run(tmp_path, tmp_path)
