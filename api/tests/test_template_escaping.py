"""Pages rely on Jinja autoescaping against XSS; a library upgrade must not turn it off."""

from pathlib import Path

import pytest

from api.main import templates as console_templates
from api.routes.photo_page import templates as public_templates

ROOT = Path(__file__).resolve().parents[1] / "templates"


@pytest.mark.parametrize("templates", [console_templates, public_templates])
def test_autoescape_is_on_for_every_template(templates):
    setting = templates.env.autoescape
    names = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file()]
    assert names
    for name in names:
        assert setting(name) if callable(setting) else setting, name
