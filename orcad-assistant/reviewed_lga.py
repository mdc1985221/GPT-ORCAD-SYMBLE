"""Exact-revision profiles for reviewed optical land-grid packages."""
import json
import re
from pathlib import Path

PROFILES = {
    '04a1745200bf5718b29e3a454d8658ef30ca59b381faee742894a4e56cd339aa': 'MT3200CP',
    '72ffc3c8ef1fee59b9b9e7779e8736b19bd4f9ee668e594755d9fdf6fca43973': 'VCNL36829UM',
}
PACKAGE = re.compile(r'(?<![A-Z0-9])(?:O?LGA(?:[ -]?\d+)?|LAND GRID ARRAY)(?![A-Z0-9])', re.I)


def project(path, selector=None):
    import assistant_core as core

    path = Path(path)
    if not path.is_file():
        return None
    source = core.source_record(path)
    digest = source['sha256']
    name = PROFILES.get(digest)
    if not name:
        return None
    file = Path(__file__).with_name('templates') / 'reviewed_lga' / (name + '.json')
    result = json.loads(file.read_text(encoding='utf8'))
    if selector:
        normalize = lambda value: re.sub(r'[^A-Z0-9]', '', str(value).upper())
        if normalize(selector) not in {normalize(result[k]) for k in ('device', 'footprint', 'selected_package')} | {
            normalize(re.sub(r'\d+$', '', result['selected_package']))
        }:
            raise ValueError('所选封装与已核对规格书不匹配：' + result['selected_package'])
    result.update(sources=[source], reviewed=[], generated=None,
                  template_match=dict(status='confirmed', sha256=digest, candidates=[name], selector=selector))
    return result
