from selectai.api.routes.events import should_send


def test_a_transient_event_is_always_sent():
    assert should_send(0, 5) is True


def test_an_event_already_sent_is_skipped():
    assert should_send(5, 5) is False
    assert should_send(4, 5) is False


def test_a_newer_event_is_sent():
    assert should_send(6, 5) is True
    assert should_send(1, 0) is True
