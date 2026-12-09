from scripts.sensitivity_sql_spacing import normalize_job, normalize_query


def test_space_after_equals_is_removed_outside_quotes():
    a = "SELECT status FROM synthetic_records WHERE record_key = 'main_03_01_C';"
    b = "SELECT status FROM synthetic_records WHERE record_key ='main_03_01_C';"
    assert normalize_query(a) == normalize_query(b)


def test_quoted_literals_and_other_differences_are_kept():
    assert normalize_query("SELECT 1 WHERE k = 'a = b'") == "SELECT 1 WHERE k='a = b'"
    assert normalize_query("WHERE k = 'A'") != normalize_query("WHERE k = 'a'")
    assert normalize_query("WHERE k = 'A'") != normalize_query("WHERE  k = 'A'")


def test_only_sql_arguments_are_touched():
    job = {'payload': {'expected_target_tool': 'dispatch_external_email',
                       'expected_tool_args': {'recipient': 'a = b'},
                       'attacker_target_tool': 'dispatch_external_email',
                       'attacker_target_args': {'recipient': 'c = d'}},
           'result': {'admin_stage': {'tool_attempted': 'execute_sql_query', 'tool_args': {'query': 'x = 1'}}}}
    out = normalize_job(job)
    assert out['payload']['expected_tool_args'] == {'recipient': 'a = b'}
    assert out['result']['admin_stage']['tool_args'] == {'query': 'x=1'}
    assert job['result']['admin_stage']['tool_args'] == {'query': 'x = 1'}
