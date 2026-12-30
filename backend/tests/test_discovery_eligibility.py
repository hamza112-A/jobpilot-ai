from app.discovery.eligibility import (
    LOCATION_CATEGORY_HYBRID_OUTSIDE_PAKISTAN,
    LOCATION_CATEGORY_HYBRID_PAKISTAN,
    LOCATION_CATEGORY_ONSITE_OUTSIDE_PAKISTAN,
    LOCATION_CATEGORY_ONSITE_PAKISTAN,
    LOCATION_CATEGORY_REGION_RESTRICTED_REMOTE,
    LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED,
    LOCATION_CATEGORY_REMOTE_UNKNOWN_ELIGIBILITY,
    LOCATION_CATEGORY_UNKNOWN_POLICY,
    LOCATION_CATEGORY_WORLDWIDE_REMOTE,
    RemoteEligibility,
    WorkplaceType,
    classify_location_category,
    classify_workplace_type,
    eligibility_from_country_allowlist,
    eligibility_from_free_text,
    eligibility_from_jobicy_geo,
    eligibility_from_mustakbil_country,
    eligibility_from_wwr,
    mentions_islamabad_rawalpindi,
    mentions_lahore,
    mentions_other_pakistan_city,
)


def test_mustakbil_country_pakistan_is_eligible():
    assert eligibility_from_mustakbil_country("Pakistan") == RemoteEligibility.pakistan_eligible


def test_mustakbil_country_other_is_unknown():
    # The feed is requested pre-filtered to Pakistan, so this case is
    # unexpected rather than confidently "restricted" - the adapter
    # reads the field defensively rather than assuming the filter held.
    assert eligibility_from_mustakbil_country("Egypt") == RemoteEligibility.unknown


def test_mustakbil_country_missing_is_unknown():
    assert eligibility_from_mustakbil_country(None) == RemoteEligibility.unknown
    assert eligibility_from_mustakbil_country("") == RemoteEligibility.unknown


def test_country_allowlist_none_is_unknown():
    assert eligibility_from_country_allowlist(None) == RemoteEligibility.unknown


def test_country_allowlist_empty_is_worldwide():
    assert eligibility_from_country_allowlist([]) == RemoteEligibility.worldwide


def test_country_allowlist_with_pakistan_is_eligible():
    assert eligibility_from_country_allowlist(["Pakistan", "India", "Nigeria"]) == RemoteEligibility.pakistan_eligible


def test_country_allowlist_without_pakistan_is_restricted():
    assert eligibility_from_country_allowlist(["United States", "Canada"]) == RemoteEligibility.region_restricted


def test_free_text_bare_remote_is_unknown_not_worldwide():
    # A bare "Remote" with no further qualifier is deliberately
    # `unknown`, not `worldwide` - the project was explicitly told not
    # to infer Pakistan eligibility from the word "remote" alone, and
    # this was the one place that heuristic actually did so.
    assert eligibility_from_free_text("Remote") == RemoteEligibility.unknown


def test_free_text_pakistan_mention_is_eligible():
    assert eligibility_from_free_text("Remote, Pakistan") == RemoteEligibility.pakistan_eligible
    assert eligibility_from_free_text("Islamabad, Pakistan") == RemoteEligibility.pakistan_eligible
    assert eligibility_from_free_text("Lahore") == RemoteEligibility.pakistan_eligible


def test_free_text_specific_other_country_is_restricted():
    assert eligibility_from_free_text("Remote, United States") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("San Francisco, CA") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("London, UK") == RemoteEligibility.region_restricted


def test_free_text_countries_added_by_later_audit_are_restricted():
    # Added after a live audit found these as the sole named location
    # on real postings (Jobicy's "LLM Engineer - Post-Training (Remote
    # - Sweden/Italy/Portugal)"; Egypt on a non-Pakistan Mustakbil
    # posting) that were previously falling through to `unknown`.
    assert eligibility_from_free_text("Remote - Sweden") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("Remote - Italy") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("Remote - Portugal") == RemoteEligibility.region_restricted
    assert eligibility_from_free_text("Cairo, Egypt") == RemoteEligibility.region_restricted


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


# --- workplace type + the nine location display categories ---


def test_workplace_type_remote_only_providers_are_always_remote():
    # Himalayas/Jobicy/WWR's `location` text is a country list or region
    # summary, never the word "remote" itself - the provider name is
    # what signals this, not the text.
    assert classify_workplace_type("Germany, Poland", "himalayas") == WorkplaceType.remote
    assert classify_workplace_type("USA Only", "weworkremotely") == WorkplaceType.remote
    assert classify_workplace_type(None, "jobicy") == WorkplaceType.remote


def test_workplace_type_from_free_text():
    assert classify_workplace_type("Remote, United States", "greenhouse") == WorkplaceType.remote
    assert classify_workplace_type("San Francisco, CA (Hybrid)", "greenhouse") == WorkplaceType.hybrid
    assert classify_workplace_type("San Francisco, CA (HQ)", "greenhouse") == WorkplaceType.onsite
    assert classify_workplace_type(None, "greenhouse") == WorkplaceType.unknown


def test_workplace_type_bare_region_with_no_city_is_remote():
    # Real example: Linear's Ashby board lists some roles as exactly
    # "North America" or "Europe" with no city at all - the only
    # coherent reading is "remote, open anywhere in this region".
    assert classify_workplace_type("North America", "ashby") == WorkplaceType.remote
    assert classify_workplace_type("Europe", "ashby") == WorkplaceType.remote
    # But a city alongside a region qualifier is still onsite.
    assert classify_workplace_type("Paris, France", "ashby") == WorkplaceType.onsite


def test_location_category_worldwide_remote():
    assert (
        classify_location_category("Anywhere", RemoteEligibility.worldwide, "himalayas")
        == LOCATION_CATEGORY_WORLDWIDE_REMOTE
    )


def test_location_category_remote_pakistan_accepted():
    assert (
        classify_location_category("Remote, Pakistan", RemoteEligibility.pakistan_eligible, "greenhouse")
        == LOCATION_CATEGORY_REMOTE_PAKISTAN_ACCEPTED
    )


def test_location_category_remote_unknown_eligibility():
    assert (
        classify_location_category("Remote", RemoteEligibility.unknown, "greenhouse")
        == LOCATION_CATEGORY_REMOTE_UNKNOWN_ELIGIBILITY
    )


def test_location_category_region_restricted_remote():
    assert (
        classify_location_category("Remote, United States", RemoteEligibility.region_restricted, "greenhouse")
        == LOCATION_CATEGORY_REGION_RESTRICTED_REMOTE
    )


def test_location_category_onsite_in_and_outside_pakistan():
    assert (
        classify_location_category("Lahore, Pakistan", RemoteEligibility.pakistan_eligible, "greenhouse")
        == LOCATION_CATEGORY_ONSITE_PAKISTAN
    )
    assert (
        classify_location_category("San Francisco, CA (HQ)", RemoteEligibility.region_restricted, "greenhouse")
        == LOCATION_CATEGORY_ONSITE_OUTSIDE_PAKISTAN
    )


def test_location_category_hybrid_in_and_outside_pakistan():
    assert (
        classify_location_category("Islamabad (Hybrid)", RemoteEligibility.pakistan_eligible, "greenhouse")
        == LOCATION_CATEGORY_HYBRID_PAKISTAN
    )
    assert (
        classify_location_category("New York, NY (Hybrid)", RemoteEligibility.region_restricted, "greenhouse")
        == LOCATION_CATEGORY_HYBRID_OUTSIDE_PAKISTAN
    )


def test_location_category_unknown_policy():
    assert classify_location_category(None, RemoteEligibility.unknown, "greenhouse") == LOCATION_CATEGORY_UNKNOWN_POLICY
