import json

CONTRACT = "contracts/fx_window_witness.py"
PATTERN = r".*data-api\.ecb\.europa\.eu.*"

HEADER = (
    "KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,"
    "OBS_STATUS,OBS_CONF,OBS_PRE_BREAK,OBS_COM,TIME_FORMAT,BREAKS,COLLECTION,"
    "COMPILING_ORG,DISS_ORG,DOM_SER_IDS,PUBL_ECB,PUBL_MU,PUBL_PUBLIC,UNIT_INDEX_BASE,"
    "COMPILATION,COVERAGE,DECIMALS,NAT_TITLE,SOURCE_AGENCY,SOURCE_PUB,TITLE,TITLE_COMPL,"
    "UNIT,UNIT_MULT"
)

# The official daily euro reference rate for June 2026, 22 working days.
JUNE = [
    ("2026-06-01", "1.1646"),
    ("2026-06-02", "1.1649"),
    ("2026-06-03", "1.1614"),
    ("2026-06-04", "1.164"),
    ("2026-06-05", "1.164"),
    ("2026-06-08", "1.154"),
    ("2026-06-09", "1.1573"),
    ("2026-06-10", "1.1539"),
    ("2026-06-11", "1.1537"),
    ("2026-06-12", "1.1567"),
    ("2026-06-15", "1.1607"),
    ("2026-06-16", "1.1594"),
    ("2026-06-17", "1.1591"),
    ("2026-06-18", "1.1461"),
    ("2026-06-19", "1.1467"),
    ("2026-06-22", "1.1456"),
    ("2026-06-23", "1.1392"),
    ("2026-06-24", "1.134"),
    ("2026-06-25", "1.1342"),
    ("2026-06-26", "1.1401"),
    ("2026-06-29", "1.1406"),
    ("2026-06-30", "1.1394"),
]

JUNE_MIN = 11340
JUNE_MAX = 11649
JUNE_MEAN = 11518


def row(day, value, currency="USD", status="A"):
    return (
        "EXR.D."
        + currency
        + ".EUR.SP00.A,D,"
        + currency
        + ",EUR,SP00,A,"
        + day
        + ","
        + value
        + ","
        + status
        + ",F,,,P1D,,A,,,,,,,99Q1=100,,,4,,4F0,,"
        + "US dollar/Euro ECB reference exchange rate,"
        + '"ECB reference exchange rate, US dollar/Euro, 2.15 pm (C.E.T.)",'
        + currency
        + ",0"
    )


def make_csv(rows):
    lines = [HEADER]
    for day, value in rows:
        lines.append(row(day, value))
    return "\r\n".join(lines) + "\r\n"


def install(direct_vm, body=None, status=200):
    direct_vm.clear_mocks()
    text = make_csv(JUNE) if body is None else body
    direct_vm.mock_web(PATTERN, {"method": "GET", "status": status, "body": text})


def june(direct_vm, direct_deploy, limit=11600):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    return contract, contract.record("USD", "2026-06-01", "2026-06-30", limit)


def test_record_keeps_the_whole_window(direct_vm, direct_deploy):
    contract, record_id = june(direct_vm, direct_deploy)
    assert record_id == "1"

    stored = json.loads(contract.get_record("1"))
    assert stored["record_key"] == "USD|2026-06-01|2026-06-30|11600"
    fx = stored["fx"]
    assert fx["currency"] == "USD"
    assert fx["start_day"] == "2026-06-01"
    assert fx["end_day"] == "2026-06-30"
    assert fx["observed_days"] == 22
    assert fx["first_day"] == "2026-06-01"
    assert fx["last_day"] == "2026-06-30"
    assert fx["min_1e4"] == JUNE_MIN
    assert fx["max_1e4"] == JUNE_MAX
    assert fx["mean_1e4"] == JUNE_MEAN
    assert fx["limit_1e4"] == 11600
    assert fx["verdict"] == "BELOW_LIMIT"
    assert fx["source"] == "ecb:EXR.D.USD.EUR.SP00.A"


def test_verdict_follows_the_stored_numbers_not_a_model(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.record("USD", "2026-06-01", "2026-06-30", 11600)
    contract.record("USD", "2026-06-01", "2026-06-30", 11500)

    loose = json.loads(contract.get_record("1"))["fx"]
    strict = json.loads(contract.get_record("2"))["fx"]
    assert loose["mean_1e4"] == strict["mean_1e4"] == JUNE_MEAN
    assert loose["observed_days"] == strict["observed_days"] == 22
    assert loose["verdict"] == "BELOW_LIMIT"
    assert strict["verdict"] == "AT_OR_ABOVE_LIMIT"
    assert contract.count() == 2


def test_a_limit_equal_to_the_mean_is_at_or_above(direct_vm, direct_deploy):
    contract, _ = june(direct_vm, direct_deploy, JUNE_MEAN)
    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["limit_1e4"] == JUNE_MEAN
    assert fx["verdict"] == "AT_OR_ABOVE_LIMIT"


def test_a_limit_one_above_the_mean_is_below(direct_vm, direct_deploy):
    contract, _ = june(direct_vm, direct_deploy, JUNE_MEAN + 1)
    assert json.loads(contract.get_record("1"))["fx"]["verdict"] == "BELOW_LIMIT"


def test_same_window_with_the_same_limit_is_rejected(direct_vm, direct_deploy):
    contract, _ = june(direct_vm, direct_deploy)
    with direct_vm.expect_revert("already recorded"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_another_currency_is_accepted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, make_csv([(day, value) for day, value in JUNE]))
    contract.record("GBP", "2026-06-01", "2026-06-30", 8700)

    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["currency"] == "GBP"
    assert fx["source"] == "ecb:EXR.D.GBP.EUR.SP00.A"


def test_unknown_currency_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("not in the supported list"):
        contract.record("XXX", "2026-06-01", "2026-06-30", 11600)


def test_lowercase_currency_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("not in the supported list"):
        contract.record("usd", "2026-06-01", "2026-06-30", 11600)


def test_start_day_must_be_iso(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("start_day must look like"):
        contract.record("USD", "01-06-2026", "2026-06-30", 11600)


def test_end_day_must_be_iso(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("end_day must look like"):
        contract.record("USD", "2026-06-01", "30.06.2026", 11600)


def test_an_impossible_calendar_day_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("start_day must look like"):
        contract.record("USD", "2026-02-30", "2026-06-30", 11600)


def test_a_year_before_the_series_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("start_day must look like"):
        contract.record("USD", "1998-12-01", "1999-01-30", 11600)


def test_the_window_must_move_forward(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("later than start_day"):
        contract.record("USD", "2026-06-01", "2026-06-01", 11600)


def test_a_window_longer_than_a_year_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("longer than this contract reads"):
        contract.record("USD", "2025-06-01", "2026-06-30", 11600)


def test_a_window_of_exactly_the_cap_is_accepted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.record("USD", "2025-06-26", "2026-06-30", 11600)
    assert json.loads(contract.get_record("1"))["fx"]["observed_days"] == 22


def test_a_zero_limit_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("between 1 and 10000000"):
        contract.record("USD", "2026-06-01", "2026-06-30", 0)


def test_a_limit_above_the_cap_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    with direct_vm.expect_revert("between 1 and 10000000"):
        contract.record("USD", "2026-06-01", "2026-06-30", 10000001)


def test_a_window_with_too_few_observations_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    thin = [row for row in JUNE][0:3]
    install(direct_vm, make_csv(thin))
    with direct_vm.expect_revert("too few"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_a_short_window_reads_only_its_own_days(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.record("USD", "2026-06-15", "2026-06-19", 11600)

    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["observed_days"] == 5
    assert fx["first_day"] == "2026-06-15"
    assert fx["last_day"] == "2026-06-19"
    assert fx["min_1e4"] == 11461
    assert fx["max_1e4"] == 11607
    assert fx["mean_1e4"] == 11544


def test_rows_without_a_value_are_skipped(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    holed = list(JUNE)
    holed[3] = (holed[3][0], "")
    install(direct_vm, make_csv(holed))
    contract.record("USD", "2026-06-01", "2026-06-30", 11600)

    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["observed_days"] == 21
    assert fx["min_1e4"] == JUNE_MIN
    assert fx["max_1e4"] == JUNE_MAX


def test_a_leap_day_counts_as_a_working_day(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    leap = [
        ("2024-02-26", "1.0850"),
        ("2024-02-27", "1.0842"),
        ("2024-02-28", "1.0836"),
        ("2024-02-29", "1.0809"),
        ("2024-03-01", "1.0805"),
    ]
    install(direct_vm, make_csv(leap))
    contract.record("USD", "2024-02-26", "2024-03-01", 10828)

    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["observed_days"] == 5
    assert fx["min_1e4"] == 10805
    assert fx["max_1e4"] == 10850
    assert fx["mean_1e4"] == 10828
    assert fx["verdict"] == "AT_OR_ABOVE_LIMIT"


def test_short_decimals_are_padded_to_four_places(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    mixed = [
        ("2026-06-01", "2"),
        ("2026-06-02", "2.5"),
        ("2026-06-03", "1.164"),
        ("2026-06-04", "2.0001"),
        ("2026-06-05", "1"),
    ]
    install(direct_vm, make_csv(mixed))
    contract.record("USD", "2026-06-01", "2026-06-05", 20000)

    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["min_1e4"] == 10000
    assert fx["max_1e4"] == 25000
    assert fx["mean_1e4"] == (20000 + 25000 + 11640 + 20001 + 10000) // 5


def test_five_decimal_rates_are_rounded_half_up(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    five = [
        ("2026-06-01", "0.86493"),
        ("2026-06-02", "0.86495"),
        ("2026-06-03", "0.8617"),
        ("2026-06-04", "0.8600"),
        ("2026-06-05", "0.867"),
    ]
    install(direct_vm, make_csv(five))
    contract.record("GBP", "2026-06-01", "2026-06-05", 8650)

    fx = json.loads(contract.get_record("1"))["fx"]
    assert fx["min_1e4"] == 8600
    assert fx["max_1e4"] == 8670
    assert fx["mean_1e4"] == 8637
    assert fx["verdict"] == "BELOW_LIMIT"


def test_a_rate_with_too_many_decimals_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    broken = list(JUNE)
    broken[1] = (broken[1][0], "1.1234567")
    install(direct_vm, make_csv(broken))
    with direct_vm.expect_revert("unusable fraction"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_an_error_status_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, "service unavailable", status=503)
    with direct_vm.expect_revert("answered by status"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_a_reply_without_the_value_column_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    broken = HEADER.replace("OBS_VALUE", "SOMETHING_ELSE")
    body = broken + "\r\n" + row("2026-06-01", "1.1646") + "\r\n"
    install(direct_vm, body)
    with direct_vm.expect_revert("no time period or value column"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_a_reply_without_rows_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, HEADER + "\r\n")
    with direct_vm.expect_revert("no observation rows"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_a_malformed_rate_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    broken = list(JUNE)
    broken[2] = (broken[2][0], "1.2.3")
    install(direct_vm, make_csv(broken))
    with direct_vm.expect_revert("more than one decimal point"):
        contract.record("USD", "2026-06-01", "2026-06-30", 11600)


def test_an_unknown_record_reads_as_an_empty_object(direct_vm, direct_deploy):
    contract, _ = june(direct_vm, direct_deploy)
    assert contract.get_record("99") == "{}"
    assert contract.get_record("0") == "{}"
    assert contract.get_record("first") == "{}"


def test_the_views_report_the_stored_order(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.record("USD", "2026-06-01", "2026-06-30", 11600)
    contract.record("USD", "2026-06-01", "2026-06-30", 11500)

    assert contract.count() == 2
    assert contract.get_key(0) == "USD|2026-06-01|2026-06-30|11600"
    assert contract.get_key(1) == "USD|2026-06-01|2026-06-30|11500"
    assert contract.get_key(2) == ""
    assert contract.get_key(-1) == ""
