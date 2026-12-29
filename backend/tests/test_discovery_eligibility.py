from app.discovery.eligibility import (
    RemoteEligibility,
    eligibility_from_country_allowlist,
    eligibility_from_free_text,
    eligibility_from_jobicy_geo,
    eligibility_from_wwr,
    mentions_islamabad_rawalpindi,
    mentions_lahore,
    mentions_other_pakistan_city,
)


def test_country_allowlist_none_is_unknown():
    assert eligibility_from_country_allowlist(None) == RemoteEligibility.unknown


def test_country_allowlist_empty_is_worldwide():
    assert eligibility_from_country_allowlist([]) == RemoteEligibility.worldwide


def test_country_allowlist_with_pakistan_is_eligible():
    assert eligibility_from_country_allowlist(["Pakistan", "India", "Nigeria"]) == RemoteEligibility.pakistan_eligible


def test_country_allowlist_without_pakistan_is_restricted():
    assert eligibility_from_country_allowlist(["United States", "Canada"]) == RemoteEligibility.region_restricted


def test_free_text_bare_remote_is_worldwide():
    assert eligibility_from_free_text("Remote") == RemoteEligibility.worldwide


def test_free_text_pakistan_mention_is_eligible():
    assert eligibility_from_free_text("Remote, Pakistan") == RemoteEligibility.pakistan_eligible
    assert eligibility_from_free_text("Islamabad, Pakistan") == RemoteEligibility.pakistan_eligible
    assert eligibility_from_free_text("Lahore") == RemoteEligibility.pakistan_eligible


def test_free_text_specific_other_country_is_restricted():
    assert eligibility_from_free_text("Remote, United States") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("San Francisco, CA") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("London, UK") == RemoteEligibility.region_restricted


def test_free_text_worldwide_markers():
    assert eligibility_from_free_text("Remote - Worldwide") == RemoteEligibility.worldwide
    assert eligibility_from_free_text("Anywhere") == RemoteEligibility.worldwide


def test_free_text_ambiguous_broad_region_is_unknown():
    # A bare "APAC"/"Asia" mention isn't confident enough to guess
    # Pakistan's inclusion either way.
    assert eligibility_from_free_text("Remote (APAC)") == RemoteEligibility.unknown
    assert eligibility_from_free_text("Remote, Asia") == RemoteEligibility.unknown


def test_free_text_missing_location_is_unknown():
    assert eligibility_from_free_text(None) == RemoteEligibility.unknown
    assert eligibility_from_free_text("") == RemoteEligibility.unknown


def test_jobicy_geo_anywhere_is_worldwide():
    assert eligibility_from_jobicy_geo("Anywhere") == RemoteEligibility.worldwide


def test_jobicy_geo_pakistan_is_eligible():
    assert eligibility_from_jobicy_geo("Pakistan") == RemoteEligibility.pakistan_eligible
    assert eligibility_from_jobicy_geo("USA, Pakistan") == RemoteEligibility.pakistan_eligible


def test_jobicy_geo_specific_countries_are_restricted():
    assert eligibility_from_jobicy_geo("USA") == RemoteEligibility.region_restricted
    assert eligibility_from_jobicy_geo("Germany, Poland") == RemoteEligibility.region_restricted


def test_jobicy_geo_bare_broad_region_is_unknown():
    assert eligibility_from_jobicy_geo("APAC") == RemoteEligibility.unknown
    assert eligibility_from_jobicy_geo("EMEA") == RemoteEligibility.unknown


def test_jobicy_geo_missing_is_unknown():
    assert eligibility_from_jobicy_geo(None) == RemoteEligibility.unknown
    assert eligibility_from_jobicy_geo("") == RemoteEligibility.unknown


def test_wwr_region_anywhere_is_worldwide():
    assert eligibility_from_wwr("Anywhere in the World", "") == RemoteEligibility.worldwide


def test_wwr_country_pakistan_is_eligible():
    assert eligibility_from_wwr("Asia Only", "Pakistan") == RemoteEligibility.pakistan_eligible


def test_wwr_specific_region_is_restricted():
    assert eligibility_from_wwr("USA Only", "") == RemoteEligibility.region_restricted
    assert eligibility_from_wwr("Canada Only", "") == RemoteEligibility.region_restricted


def test_wwr_ambiguous_broad_region_is_unknown():
    assert eligibility_from_wwr("Asia Only", "") == RemoteEligibility.unknown
    assert eligibility_from_wwr("EMEA Only", "") == RemoteEligibility.unknown


def test_wwr_missing_signal_is_unknown():
    assert eligibility_from_wwr(None, None) == RemoteEligibility.unknown
    assert eligibility_from_wwr("", "") == RemoteEligibility.unknown


def test_city_bucket_detection():
    assert mentions_islamabad_rawalpindi("Islamabad, Pakistan")
    assert mentions_islamabad_rawalpindi("Rawalpindi")
    assert not mentions_islamabad_rawalpindi("Lahore")

    assert mentions_lahore("Lahore, Pakistan")
    assert not mentions_lahore("Karachi")

    assert mentions_other_pakistan_city("Karachi")
    assert mentions_other_pakistan_city("Faisalabad")
    assert not mentions_other_pakistan_city("Lahore")
