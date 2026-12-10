"""Small reviewable Actions summary; complete evidence remains in the artifact."""
import argparse
import json
from pathlib import Path


AUDIT_LABELS = {
    'source_verification': 'Frozen source verification',
    'db_master_integrity_fingerprint': 'Master DB integrity + fingerprint',
    'db_examples_integrity_fingerprint': 'Examples DB integrity + fingerprint',
    'db_chinese_sidecar_integrity_fingerprint': 'Chinese DB integrity + fingerprint',
    'chinese_correction_inputs': 'Chinese correction inputs',
    'chinese_sidecar_corrections': 'Chinese sidecar correction proof',
    'chinese_reconstruction': 'Chinese source reconstruction',
    'chinese_references_and_candidates': 'Chinese references + candidates',
    'chinese_supplements': 'Chinese supplements',
    'chinese_public_corrections': 'Chinese public correction proof',
    'chinese_candidate_normalization': 'Chinese candidate comparison copy',
    'paged_catalog': 'Paging',
    'japanese_catalog': 'Japanese catalog',
    'japanese_learning': 'Japanese learning examples',
    'pitch_accent': 'Pitch accent',
    'catalog_cache_checks': 'Repeated catalog checks (3 per candidate run)',
}


def total(values):
    values = list(values)
    return round(sum(values), 3) if values and all(type(v) in (int, float) for v in values) else '—'


def audit_total(result):
    if 'audit_wall_seconds' in result:
        return result['audit_wall_seconds']
    return total(result['audit_seconds'].values()) if result.get('audit_seconds') else '—'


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
    lines += ['', '| Build | cold_build_total (s) | Wall incl. verification (s) | Audits (s) | Export (s) | Seal (s) |',
              '| --- | ---: | ---: | ---: | ---: | ---: |']
    runs = [(name, result) for name, result in report.get('runs', {}).items()]
    for prefix, field in [('DB cache', 'layer_cache_scenarios'), ('JSON cache', 'export_cache_scenarios')]:
        runs += [(prefix + ' / ' + name, result) for name, result in report.get(field, {}).items()]
    for name, result in runs:
        times = result.get('phase_seconds', {})
        lines.append(f'| {name} | {times.get("cold_build_total", "—")} | '
                     f'{result.get("subprocess_wall_seconds", "—")} | {audit_total(result)} | '
                     f'{times.get("public_export_excluding_tomoshi", "—")} | {times.get("seal", "—")} |')
    if runs:
        cold = total(result.get('phase_seconds', {}).get('cold_build_total') for _, result in runs)
        wall = total(result.get('subprocess_wall_seconds') for _, result in runs)
        audits = total(audit_total(result) for _, result in runs)
        lines.append(f'| **All {len(runs)} builds** | **{cold}** | **{wall}** | **{audits}** | — | — |')
    lines += ['', '`cold_build_total` is the existing build-phase measurement. Subprocess wall time includes '
              'source verification, independent audits and repeated catalog checks. Audit times are included in wall time. '
              'For grouped parallel audits, the Audits column uses non-overlapping `audit_wall_seconds`, '
              'not the sum of concurrent worker elapsed values. '
              'Parent-process comparison/cleanup and remote cache transfer are excluded. '
              'Older reports without these measurements show —; incomplete totals also show —.']
    topology = report.get('execution', {}).get('topology')
    if topology in ('independent-cache-jobs', 'parallel-seed-json-branches', 'early-json-seed'):
        lines += ['', 'Baseline and candidate cold builds ran sequentially on the same runner. '
                  'The All builds row is cumulative work across jobs and any overlapping scenarios, not workflow elapsed time. '
                  'No cross-runner cache speedup percentages are reported.']
        if topology == 'early-json-seed':
            lines += ['', 'The DB seed ran on a separate runner and enabled an early pending JSON seed '
                      'without waiting for the cold comparison. '
                      'Warm and recovery consumers waited for the strict cold reference and exact pending-proof acceptance. '
                      'Pending records were bound to the original DB result SHA and never granted publication eligibility. '
                      'The JSON seed supplied independently verified private snapshots to the warm branch '
                      'and the branch with ordered missing → corrupt repairs. '
                      'The latter retained two consecutive repairs on the same writable cache. '
                      'Quality and browser jobs ran from the verified cold candidate and remained mandatory '
                      'final gates; their work is outside these nine build measurements.']
        elif topology == 'parallel-seed-json-branches':
            lines += ['', 'The DB seed ran on a separate runner, then its complete evidence and snapshot identity '
                      'were joined with the cold candidate before cache consumers could run. '
                      'The JSON seed supplied independently verified private snapshots to the warm branch '
                      'and the sequential missing → corrupt recovery branch. '
                      'The latter retained two consecutive repairs on the same writable cache. '
                      'Quality and browser jobs ran from the verified cold candidate and remained mandatory '
                      'final gates; their work is outside these nine build measurements.']
        else:
            lines += ['', 'The DB and JSON cache correctness chains used separate writable snapshots in separate jobs.']
    pipelines = {}
    for _, result in runs:
        pipeline = result.get('scenario_pipeline')
        if pipeline:
            pair = tuple(sorted(pipeline['scenarios'],
                                key=lambda name: pipeline['scenarios'][name]['started_seconds']))
            if pair in pipelines and pipelines[pair] != pipeline:
                raise ValueError('cache pipeline diagnostic differs between paired scenarios')
            pipelines[pair] = pipeline
    if pipelines:
        lines += ['', '### Cache recovery process overlap', '',
                  'Cache mutations and production builds remain ordered on the same private cache. '
                  'Only after the preceding build has sealed its output and finished database inspection '
                  'may its remaining read-only audits overlap the next build. Both complete audited results remain required. '
                  'The pair measurement below is separate from cumulative subprocess work; it is not an additional '
                  'duration to add to the table above or a measured speedup against another runner.', '',
                  '| Cache pair | Pair elapsed (s) |', '| --- | ---: |']
        for pair, pipeline in pipelines.items():
            lines.append('| ' + ' → '.join(pair) + ' | ' + str(pipeline['pair_wall_seconds']) + ' |')
        lines += ['', 'Relative process start, sealed-build readiness and completion times are recorded in '
                  '`scenario_pipeline`, outside deterministic content evidence.']
    audit_stages = {}
    for _, result in runs:
        for stage, seconds in result.get('audit_seconds', {}).items():
            audit_stages.setdefault(stage, []).append(seconds)
    if audit_stages:
        lines += ['', 'Individual worker-stage elapsed values below can overlap within an audit group.', '',
                  '| Audit stage | Total (s) | Timed builds |', '| --- | ---: | ---: |']
        for stage, values in audit_stages.items():
            lines.append(f'| {AUDIT_LABELS.get(stage, stage)} | {total(values)} | {len(values)} |')
    japanese_phases = {}
    for _, result in runs:
        profile = result.get('audit_profiles', {}).get('japanese_catalog', {})
        for phase, seconds in profile.get('phases_seconds', {}).items():
            japanese_phases.setdefault(phase, []).append(seconds)
    if japanese_phases:
        lines += ['', 'Japanese audit subphases are already included in Japanese catalog elapsed time above. '
                  'They are diagnostic intervals, not additional wall time or content proof.', '',
                  '| Japanese audit subphase | Total (s) | Timed builds |', '| --- | ---: | ---: |']
        for phase, values in japanese_phases.items():
            lines.append(f'| {phase} | {total(values)} | {len(values)} |')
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
