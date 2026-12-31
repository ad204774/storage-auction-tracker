"""The StorageTreasures list empties while it loads. Reading it too early gave 0 auctions (Dec 2026)."""
import pytest

from tracker.sources import storagetreasures as st


class FakePage:
    """Shows one list of links per 500 ms step; the last one stays."""

    def __init__(self, *steps):
        self.steps, self.t = steps, 0

    def eval_on_selector_all(self, *_):
        return self.steps[min(self.t // 500, len(self.steps) - 1)]

    def wait_for_timeout(self, ms):
        self.t += ms


def test_waits_through_an_empty_list_and_a_second_load():
    old, new = ["/a"], ["/a", "/b"]
    page = FakePage(old, *[[]] * 14, new, new, *[[]] * 8, new)
    st.wait_for_tiles(page, more_than=1)
    assert page.t >= (1 + 14 + 2 + 8) * 500 + 3_000


def test_gives_up_with_an_error_instead_of_reporting_no_auctions():
    with pytest.raises(TimeoutError):
        st.wait_for_tiles(FakePage([]), timeout_ms=5_000)


def test_reads_the_sites_own_total():
    assert st.total_shown("<div>Total Auctions: <b>1,423</b></div>") == 1423
    assert st.total_shown("<div>Loading</div>") is None
