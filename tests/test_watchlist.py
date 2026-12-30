import pytest

from uzma import watchlist as wl


def test_readding_when_list_is_full_is_not_an_error(sf, settings, monkeypatch):
    monkeypatch.setattr(wl, "MAX_WATCH", 1)
    assert wl.add(sf, settings, "UZ7011340005") is True
    assert wl.add(sf, settings, "UZ7011340005") is False  # avval bor: limit xatosi emas
    with pytest.raises(ValueError):
        wl.add(sf, settings, "UZ7044760005")
    assert wl.watch_isins(sf, settings) == ["UZ7011340005"]
