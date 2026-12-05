# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""FxWindowWitness: the average European Central Bank reference rate over a window.

A payment that settles on an average exchange rate needs three things: the
number it settles on, the number of observations behind it, and evidence that
nobody picked the window afterwards to hit a target. This contract records all
three for one currency pair and one window of the official daily ECB series.

The caller supplies the window and a limit. Code derives the verdict from the
integers that were stored, never from a model, and the record keeps the minimum,
the maximum and the observation count so a reader can see the shape of the
window rather than only its average.

Validators re-read the same published series and must reproduce every field.
"""

from genlayer import *
import json

ENDPOINT = "https://data-api.ecb.europa.eu/service/data/EXR/D.{cur}.EUR.SP00.A"
CURRENCIES = (
    "USD", "GBP", "JPY", "CHF", "PLN", "CZK", "HUF", "SEK", "DKK", "NOK",
    "CAD", "AUD", "CNY", "TRY", "RON", "ILS", "INR", "KRW", "MXN", "BRL",
    "ZAR", "SGD", "HKD", "NZD",
)
SOURCE_PREFIX = "ecb:EXR.D."
MIN_OBSERVATIONS = 5
MAX_WINDOW_DAYS = 370
MAX_LIMIT_1E4 = 10000000
MAX_CSV_LINES = 2000
MAX_FRACTION_DIGITS = 4
MAX_READ_DIGITS = 6
FIRST_DAY_YEAR = 1999


def _is_day(value: str) -> bool:
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        return False
    if not (value[0:4] + value[5:7] + value[8:10]).isdigit():
        return False
    year = int(value[0:4])
    month = int(value[5:7])
    day = int(value[8:10])
    if year < FIRST_DAY_YEAR or month < 1 or month > 12 or day < 1:
        return False
    days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        days_in_month[1] = 29
    return day <= days_in_month[month - 1]


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _day_ordinal(value: str) -> int:
    """Days since 1999-01-01, enough to compare and measure windows."""
    year = int(value[0:4])
    month = int(value[5:7])
    day = int(value[8:10])
    months = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    total = day - 1
    index = 0
    while index < month - 1:
        total = total + months[index]
        if index == 1 and _is_leap(year):
            total = total + 1
        index = index + 1
    while year > FIRST_DAY_YEAR:
        total = total + 365
        if _is_leap(year - 1):
            total = total + 1
        year = year - 1
    return total


def _to_1e4(value: str) -> int:
    """Turn a published rate such as 1.1646 into the integer 11646.

    Some series are printed with five decimals, for example 0.86493, so the
    value is read at up to six decimals and rounded half up to four. Only
    integers are used, and every validator applies the same rule.
    """
    text = value.strip()
    if len(text) < 1 or len(text) > 15:
        raise gl.vm.UserError("a published rate is not a plain decimal: " + text)
    parts = text.split(".")
    if len(parts) > 2:
        raise gl.vm.UserError("a published rate has more than one decimal point: " + text)
    whole = parts[0]
    if len(whole) < 1 or not whole.isdigit():
        raise gl.vm.UserError("a published rate has no integer part: " + text)
    fraction = ""
    if len(parts) == 2:
        fraction = parts[1]
        if len(fraction) < 1 or len(fraction) > MAX_READ_DIGITS or not fraction.isdigit():
            raise gl.vm.UserError("a published rate has an unusable fraction: " + text)
    padding = fraction + "000000"
    read = int(whole) * 1000000 + int(padding[0:MAX_READ_DIGITS])
    return (read + 50) // 100


def _url(currency: str, start_day: str, end_day: str) -> str:
    return (
        ENDPOINT.replace("{cur}", currency)
        + "?startPeriod="
        + start_day
        + "&endPeriod="
        + end_day
        + "&format=csvdata"
    )


def _aggregate(body: str, start_day: str, end_day: str) -> dict:
    lines = []
    for raw_line in body.split(chr(10)):
        line = raw_line.strip()
        if line != "":
            lines.append(line)
    if len(lines) < 2:
        raise gl.vm.UserError("the reply has no observation rows")
    if len(lines) > MAX_CSV_LINES:
        raise gl.vm.UserError("the reply has more rows than this contract reads")

    header = lines[0].split(",")
    time_index = -1
    value_index = -1
    index = 0
    while index < len(header):
        name = header[index].strip()
        if name == "TIME_PERIOD":
            time_index = index
        if name == "OBS_VALUE":
            value_index = index
        index = index + 1
    if time_index < 0 or value_index < 0:
        raise gl.vm.UserError("the reply has no time period or value column")
    if time_index > 10 or value_index > 12:
        raise gl.vm.UserError("the reply has an unexpected column layout")

    needed = time_index
    if value_index > needed:
        needed = value_index

    days = []
    values = []
    for line in lines[1:]:
        columns = line.split(",")
        if len(columns) <= needed:
            continue
        day = columns[time_index].strip()
        text = columns[value_index].strip()
        if text == "":
            continue
        if _is_day(day) is False:
            continue
        if day < start_day or day > end_day:
            continue
        days.append(day)
        values.append(_to_1e4(text))

    if len(values) == 0:
        raise gl.vm.UserError("the window has no published observation")
    if len(values) < MIN_OBSERVATIONS:
        raise gl.vm.UserError(
            "the window has only " + str(len(values)) + " observations, which is too few"
        )

    lowest = values[0]
    highest = values[0]
    total = 0
    index = 0
    while index < len(values):
        if values[index] < lowest:
            lowest = values[index]
        if values[index] > highest:
            highest = values[index]
        total = total + values[index]
        index = index + 1

    first_day = days[0]
    last_day = days[0]
    index = 0
    while index < len(days):
        if days[index] < first_day:
            first_day = days[index]
        if days[index] > last_day:
            last_day = days[index]
        index = index + 1

    return {
        "observed_days": len(values),
        "first_day": first_day,
        "last_day": last_day,
        "min_1e4": lowest,
        "max_1e4": highest,
        "mean_1e4": total // len(values),
    }


class FxWindowWitness(gl.Contract):
    next_id: u256
    records: TreeMap[str, str]
    order: DynArray[str]

    def __init__(self):
        self.next_id = u256(1)

    @gl.public.write
    def record(self, currency: str, start_day: str, end_day: str, limit_1e4: u256) -> str:
        if currency not in CURRENCIES:
            raise gl.vm.UserError("currency is not in the supported list")
        if not _is_day(start_day):
            raise gl.vm.UserError("start_day must look like 2026-06-01")
        if not _is_day(end_day):
            raise gl.vm.UserError("end_day must look like 2026-06-30")
        if end_day <= start_day:
            raise gl.vm.UserError("end_day must be later than start_day")
        window = _day_ordinal(end_day) - _day_ordinal(start_day)
        if window > MAX_WINDOW_DAYS:
            raise gl.vm.UserError("the window is longer than this contract reads")
        limit = int(limit_1e4)
        if limit < 1 or limit > MAX_LIMIT_1E4:
            raise gl.vm.UserError("limit_1e4 must be between 1 and 10000000")

        record_key = currency + "|" + start_day + "|" + end_day + "|" + str(limit)
        if self.records.get(record_key, "") != "":
            raise gl.vm.UserError("this currency, window and limit are already recorded")

        url = _url(currency, start_day, end_day)
        source = SOURCE_PREFIX + currency + ".EUR.SP00.A"

        def leader_fn() -> str:
            response = gl.nondet.web.get(url)
            if response.status != 200:
                raise gl.vm.UserError("the data host answered by status " + str(response.status))
            try:
                body = response.body.decode("utf-8", "replace")
            except Exception:
                raise gl.vm.UserError("the reply is not readable text")

            summary = _aggregate(body, start_day, end_day)
            if summary["mean_1e4"] >= limit:
                verdict = "AT_OR_ABOVE_LIMIT"
            else:
                verdict = "BELOW_LIMIT"

            return json.dumps(
                {
                    "currency": currency,
                    "start_day": start_day,
                    "end_day": end_day,
                    "observed_days": summary["observed_days"],
                    "first_day": summary["first_day"],
                    "last_day": summary["last_day"],
                    "min_1e4": summary["min_1e4"],
                    "max_1e4": summary["max_1e4"],
                    "mean_1e4": summary["mean_1e4"],
                    "limit_1e4": limit,
                    "verdict": verdict,
                    "source": source,
                },
                sort_keys=True,
            )

        def validator_fn(leaders_res) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                return False
            try:
                proposed = json.loads(leaders_res.calldata)
                checked = json.loads(leader_fn())
            except Exception:
                return False
            if not isinstance(proposed, dict):
                return False
            return proposed == checked

        result = json.loads(gl.vm.run_nondet(leader_fn, validator_fn))

        record_id = str(int(self.next_id))
        record = {"id": record_id, "record_key": record_key, "fx": result}
        self.records[record_key] = json.dumps(record, sort_keys=True)
        self.order.append(record_key)
        self.next_id = u256(int(self.next_id) + 1)
        return record_id

    @gl.public.view
    def get_record(self, record_id: str) -> str:
        index = record_id.strip()
        if not index.isdigit():
            return "{}"
        position = int(index) - 1
        if position < 0 or position >= len(self.order):
            return "{}"
        return self.records.get(self.order[position], "{}")

    @gl.public.view
    def count(self) -> u32:
        return len(self.order)

    @gl.public.view
    def get_key(self, position: int) -> str:
        if position < 0 or position >= len(self.order):
            return ""
        return self.order[position]
