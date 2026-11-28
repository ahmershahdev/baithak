from apps.core.limits import within


def test_the_window_lets_events_in_up_to_the_limit() -> None:
    times: list[float] = []
    for at in (0.0, 1.0, 2.0):
        allowed, times = within(times, at, limit=3, window=10)
        assert allowed

    allowed, kept = within(times, 3.0, limit=3, window=10)

    assert not allowed
    assert kept == [0.0, 1.0, 2.0]


def test_old_events_slide_out() -> None:
    allowed, kept = within([0.0, 1.0, 2.0], 10.5, limit=3, window=10)

    assert allowed
    assert kept == [1.0, 2.0, 10.5]
