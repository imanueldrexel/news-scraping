"""SYS-371 (#770): from the default tab, a Tokoh or Lembaga chip opens the `makro` tab, which filters by kind."""
import html as htmllib
import json
import re

import pytest

from tests.unit.test_sys367_acceptance import _get, world  # noqa: F401


def _chip_vals(html):
    found = re.findall(r"""name="jenis" value="(\w*)"[^>]*?hx-vals='([^']*)'""", html, re.S)
    return {value: json.loads(htmllib.unescape(vals)) for value, vals in found}


@pytest.mark.parametrize("path,all_tab", [("/entitas", None), ("/entitas?tab=makro", "makro")])
@pytest.mark.parametrize("hx", [False, True])
def test_the_kind_chips_open_the_tab_that_filters(world, path, all_tab, hx):
    vals = _chip_vals(_get(world, path, hx=hx))
    assert vals["PERSON"].get("tab") == vals["ORGANIZATION"].get("tab") == "makro", vals
    assert vals[""].get("tab") == all_tab, vals
