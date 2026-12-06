"""Check that the version in the blueprint description matches the newest CHANGELOG entry.

Run:  python tests/check_version.py
"""
import os, re, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
bp = open(os.path.join(ROOT, 'blueprints', 'automation', 'zaptec_balancing_peak_limit.yaml'), encoding='utf-8').read()
cl = open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8').read()

m_bp = re.search(r'\*\*Version (\d+\.\d+\.\d+)\*\*', bp)
m_cl = re.search(r'^## (\d+\.\d+\.\d+)', cl, re.M)
if not m_bp:
    sys.exit('No "**Version x.y.z**" found in the blueprint description')
if not m_cl:
    sys.exit('No "## x.y.z" entry found in CHANGELOG.md')
if m_bp.group(1) != m_cl.group(1):
    sys.exit(f'Version mismatch: blueprint {m_bp.group(1)}, CHANGELOG {m_cl.group(1)}')
print(f'Version {m_bp.group(1)} OK')
