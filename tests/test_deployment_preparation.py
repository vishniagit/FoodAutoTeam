import json
from apps.api.services import deployment_preparation as prep


def test_setup_distinguishes_archive_from_real_restore_and_does_not_expose_credentials(tmp_path,monkeypatch):
    monkeypatch.setattr(prep,'ROOT',tmp_path)
    monkeypatch.setattr(prep,'image_configured',lambda _:False)
    monkeypatch.setattr(prep,'search_configuration',lambda _:(False,{}))
    monkeypatch.setenv('OPENAI_API_KEY','private-fixture-value')
    folder=tmp_path/'artifacts/backups/verification/run';folder.mkdir(parents=True)
    (folder/'result.json').write_text(json.dumps({'status':'passed','data_restored':True,'stopped':True,
        'finished_at':'2026-10-21T23:00:00Z','tables':187}))
    result=prep.overview({'tenant_id':'one','demo':False})
    assert result['backup']['restore_verified_at'] and result['backup']['restored_tables']==187
    assert not result['backup']['archive_readable'] and not result['backup']['offsite_verified']
    assert not result['external_checks_run'] and not result['data_lifecycle']['deletion_enabled']
    assert 'private-fixture-value' not in str(result)
