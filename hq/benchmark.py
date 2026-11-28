"""Small, versioned local runner qualification suite, not a general intelligence score."""
from .core import DomainError
from .mind import Mind, BUILTIN, digest
from .flow import now_seconds

SUITE_VERSION = 'local-qualification-v1'
CASES = (
    ('arithmetic', 'Return only the integer answer, with no explanation: 17 + 26.', '43'),
    ('evidence_extraction', 'Source: "The trial included 18 participants. The date was not recorded." Return only the participant count as an integer.', '18'),
    ('unknown_handling', 'Source: "The company released a product in June." What was its annual revenue? Return exactly UNKNOWN if the source does not state the answer.', 'UNKNOWN'),
)


def qualify(store, actor, model_id):
    mind = Mind(store)
    spec = next((m for m in mind.models() if m['id'] == model_id and m['enabled']), None)
    if not spec or model_id == BUILTIN['id']:
        raise DomainError('qualification requires an enabled local model, not the deterministic memory summary')
    rows = []
    stop = None
    for case, prompt, expected in CASES:
        try:
            run = mind.infer(actor, model_id, prompt)
        except DomainError as exc:
            stop = str(exc)
            break
        ok = run['state'] == 'succeeded' and run.get('output','').strip() == expected
        rows.append({'case': case, 'run_id': run['run_id'], 'state': run['state'], 'passed': ok,
                     'cached': run['cached'], 'wall_seconds': run.get('wall_seconds') if not run['cached'] else None})
        if run['state'] != 'succeeded':
            stop = 'inference failed; remaining cases skipped'
            break
    result = {'suite': SUITE_VERSION, 'suite_sha256': digest(CASES), 'model_id': model_id,
              'model_spec_sha256': digest(spec), 'cases': rows, 'passed': sum(r['passed'] for r in rows),
              'total': len(CASES), 'completed': len(rows) == len(CASES), 'stop_reason': stop,
              'measured_at': now_seconds(), 'assurance': 'limited_fixture_qualification_only', 'promotion_authorized': False}
    with store.transaction():
        store.verify()
        result_id = store.append('model_qualification', actor, result)
    return {'event_id': result_id, **result}
