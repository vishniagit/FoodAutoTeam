from scripts.scan_repository_secrets import scan

def test_known_shapes_report_only_location_not_secret_value(tmp_path):
    credential='sk-'+('A1'*15)
    private='-----BEGIN '+'PRIVATE KEY-----'
    path=tmp_path/'sample.py';path.write_text('x="'+credential+'"\n'+private,encoding='utf-8')
    findings=scan(tmp_path)
    assert {row['category'] for row in findings}=={'provider_key','private_key'}
    assert {row['line'] for row in findings}=={1,2}
    assert credential not in str(findings) and private not in str(findings)
    assert all(set(row)=={'path','line','category'} for row in findings)

def test_ignored_dependency_folders_and_binary_files(tmp_path):
    credential='sk-'+('A1'*15)
    folder=tmp_path/'.tools';folder.mkdir();(folder/'fixture.txt').write_text(credential,encoding='utf-8')
    (tmp_path/'binary.bin').write_bytes(b'\xff\xfe')
    assert scan(tmp_path)==[]

def test_literal_credential_and_explicit_example_reference(tmp_path):
    value='SyntheticPass'+str(123456)
    (tmp_path/'sample.txt').write_text('password="'+value+'"\napi_key="${SAFE_REFERENCE}"',encoding='utf-8')
    found=scan(tmp_path)
    assert len(found)==1 and found[0]['category']=='literal_credential' and found[0]['line']==1
    assert value not in str(found)
