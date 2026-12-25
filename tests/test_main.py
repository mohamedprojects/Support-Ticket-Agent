import pytest

from worker.main import describe


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_local_database_is_named(host):
    assert describe(host).startswith("LOCAL")
    assert "USE_ONLINE=1" in describe(host)


@pytest.mark.parametrize("host", ["db.example.supabase.co", "aws-0-eu.pooler.supabase.com"])
def test_online_database_is_named(host):
    assert describe(host).startswith("ONLINE")
