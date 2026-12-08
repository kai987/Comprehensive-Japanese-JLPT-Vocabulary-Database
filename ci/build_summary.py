"""Small reviewable Actions summary; complete evidence remains in the artifact."""
import argparse
import json
from pathlib import Path


def render(report):
    passed = report.get('equivalent') is True
    lines = ['## Complete dictionary build', '',
             '**' + ('PASS — equivalent verified content' if passed else 'FAIL — inspect full evidence') + '**', '',
             'Full per-entry changes, hashes and independent audit evidence are in the '
             '`production-build-comparison` artifact.', '',
             '| Check | Value |', '| --- | --- |']
    matching = report.get('matching_verification', {})
    corrections = report.get('correction_verification', {})
    counts = [('Master entries', report.get('runs', {}).get('candidate', {}).get('public_summary', {}).get('entries', '—')),
              ('Applied Chinese corrections', corrections.get('statuses', {}).get('applied', 0)),
              ('Chinese supplements', report.get('supplement_extension', {}).get('count', 0)),
              ('Reference entries', report.get('reference_extension', {}).get('count', 0)),
              ('Sense candidates', matching.get('count', 0)),
              ('v2 candidates retained', matching.get('vs_v2', {}).get('retained', '—')),
              ('v2 candidates removed', matching.get('vs_v2', {}).get('removed', '—')),
              ('v2 candidates retargeted', matching.get('vs_v2', {}).get('retargeted', '—'))]
    paging = report.get('paging_verification') or {}
    if paging:
        counts += [('Verified browse combinations', paging.get('combinations', 0)),
                   ('Verified indexed rows', paging.get('indexed_rows', 0)),
                   ('Additional paging files', paging.get('file_count', 0))]
    lines.extend(f'| {name} | {value} |' for name, value in counts)
    lines += ['', '| Build | Total (s) | Export (s) | Seal (s) |', '| --- | ---: | ---: | ---: |']
    runs = [(name, result) for name, result in report.get('runs', {}).items()]
    for prefix, field in [('DB cache', 'layer_cache_scenarios'), ('JSON cache', 'export_cache_scenarios')]:
        runs += [(prefix + ' / ' + name, result) for name, result in report.get(field, {}).items()]
    for name, result in runs:
        times = result.get('phase_seconds', {})
        lines.append(f'| {name} | {times.get("cold_build_total", "—")} | '
                     f'{times.get("public_export_excluding_tomoshi", "—")} | {times.get("seal", "—")} |')
    if report.get('export_cache_scenarios'):
        checked = all(value.get('exact_evidence_matches_uncached') is True
                      for value in report['export_cache_scenarios'].values())
        lines += ['', 'JSON cache scenarios: **' + ('exact evidence equal' if checked else 'incomplete — inspect evidence') + '**. '
                  'Timings exclude remote cache upload/download.']
    lines += ['', 'Source SHA-256:', '',
              '- JMdict: `' + str(report.get('source_sha256', '—')) + '`',
              '- Examples: `' + str(report.get('examples_sha256', '—')) + '`', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    print(render(json.loads(args.report.read_text())), end='')


if __name__ == '__main__':
    main()
