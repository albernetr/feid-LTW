"""What the Observer saw, per observed module (CR-2, CR-16): its interfaces, how many calls, the drift still pending,
the interfaces with no baseline yet, the last activity and, from its tap, the company and the owner."""
from __future__ import annotations


def module_summaries(interfaces: list[dict], taps: list[dict]) -> list[dict]:
    """`interfaces`: {module, count, drift, baseline, last_seen}; `taps`: {name, company, owner}. Sorted by module."""
    rows = {}
    for doc in sorted(interfaces, key=lambda i: (i['module'].lower(), i['path_template'], i['method'])):
        row = rows.setdefault(doc['module'].lower(), {'module': doc['module'], 'interfaces': 0, 'calls': 0, 'drift': 0,
                                                      'unbaselined': 0, 'last_seen': ''})
        row['interfaces'] += 1
        row['calls'] += doc['count']
        row['drift'] += len(doc['drift'])
        row['unbaselined'] += 0 if doc.get('baseline') else 1
        row['last_seen'] = max(row['last_seen'], doc['last_seen'])
    for name, tap in {t['name'].lower(): t for t in taps}.items():
        row = rows.setdefault(name, {'module': tap['name'], 'interfaces': 0, 'calls': 0, 'drift': 0, 'unbaselined': 0,
                                     'last_seen': ''})
        row['company'], row['owner'] = tap.get('company', ''), tap.get('owner', '')
    return sorted(rows.values(), key=lambda r: r['module'].lower())
