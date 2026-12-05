# FxWindowWitness

A GenLayer Intelligent Contract that records one currency over one window of the official European Central Bank reference rates: how many working days the window holds, the first and the last of them, the minimum, the maximum, the mean as an exact integer, and a verdict against a limit the caller had to fix before the number was known.

## What it records

A `record` fixes a currency, a window and a limit, then reads the published daily series for that window:

```json
{
  "id": "1",
  "record_key": "USD|2026-06-01|2026-06-30|11600",
  "fx": {
    "currency": "USD",
    "start_day": "2026-06-01",
    "end_day": "2026-06-30",
    "observed_days": 22,
    "first_day": "2026-06-01",
    "last_day": "2026-06-30",
    "min_1e4": 11340,
    "max_1e4": 11649,
    "mean_1e4": 11518,
    "limit_1e4": 11600,
    "verdict": "BELOW_LIMIT",
    "source": "ecb:EXR.D.USD.EUR.SP00.A"
  }
}
```

Every rate is stored as an integer in units of one ten-thousandth, so `11518` is `1.1518`. Nothing in the contract uses floating point.

| Method | Question it answers | Outcomes |
| --- | --- | --- |
| `record(currency, start_day, end_day, limit_1e4)` | What did the series average over this window, and how does it sit against my limit? | `AT_OR_ABOVE_LIMIT` or `BELOW_LIMIT` |
| `get_record(record_id)` | What was stored for this record? | the JSON above, or `{}` |
| `count()` | How many records exist? | a number |
| `get_key(position)` | Which window and limit sit at this position? | a key such as `USD\|2026-06-01\|2026-06-30\|11600`, or an empty string |

## Why the window has to be fixed first

Contracts that settle on an average exchange rate are common, and so is the argument that follows them. A rate that is read on a single day can be argued about as an outlier. An average is harder, but only if the window was decided before anyone saw the numbers. Pick the window afterwards and almost any average can be produced: a month that starts after a currency run, a week that ends before a central bank meeting, a quarter trimmed to the calm part.

So the window and the limit are part of the record key, and both are fixed when the record is written. The same currency and the same window under two different limits produces two records with identical aggregates and different verdicts, which is the point: the numbers are the evidence, the limit is the question, and the two are never mixed up.

The record also keeps the observation count, the first day, the last day, the minimum and the maximum. A mean alone hides whether a window was calm or violent, and the minimum and maximum make that visible without needing the full series on chain.

## Consensus design

There is no language model in this contract. The only non deterministic step is one HTTP fetch, and the rest is string parsing and integer arithmetic.

`record` runs inside `gl.vm.run_nondet`. The leader fetches the CSV, keeps the rows inside the window, converts each rate to an integer, and returns a JSON object. The validator fetches the same series itself, repeats the whole computation, and accepts only on full equality:

```python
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
```

Every field is inside that comparison: the currency, both ends of the window, the observation count, the first and last day, the minimum, the maximum, the mean, the limit, the verdict and the source name. No field is decided by the leader alone.

The arithmetic is integer arithmetic on purpose. The CSV prints rates as decimals such as `1.1646`, so `_to_1e4` splits the string at the decimal point and builds `11646` without ever creating a float. Some series are printed with five decimals, for example the pound at `0.86493`, so the reader takes up to six decimals and rounds half up to four before anything is added. That rule is deterministic, applied to every row by the leader and by every validator, and documented in the source. The mean is the integer sum divided by the count, which floors by definition.

Sixteen paths revert instead of writing: a currency outside the supported list, a start or end day that is not `YYYY-MM-DD`, a day that does not exist in the calendar, a year before 1999, an end day that is not later than the start, a window longer than 370 days, a limit outside 1 to 10000000, a duplicate window and limit, an error status from the data host, a reply missing the time or value column, a reply with an unexpected column layout, a reply with more rows than the contract reads, a reply with no rows, a window with fewer than five published observations, and a rate that cannot be read as a decimal.

The five observation floor is deliberate. A window that the publisher barely covered is not an average, and a record of two points pretending to be a monthly rate would be worse than no record at all.

## Live runs on Studionet

Chain `61999`, contract [`0x02F3557A88537533049318354aaf0a687F5f3ADE`](https://explorer-studio.genlayer.com/address/0x02F3557A88537533049318354aaf0a687F5f3ADE), deployer `0x264465Ee4bCe6E6ba6be6c976dE8CfccA2148B09`. Every call used 0 GEN in execution mode `Normal (Full Consensus)`.

| Step | Transaction | Consensus | Result |
| --- | --- | --- | --- |
| Deploy | [`0x5e711d0e...5bd45176`](https://explorer-studio.genlayer.com/tx/0x5e711d0e99015eea6375c38e41fb761b32dd2f99840b424dbd3cd6535bd45176) | Finalized, 3 of 5 agree, none against | contract created |
| `record` USD, June 2026, limit `11600` | [`0xf238484e...f9ca56c8a7`](https://explorer-studio.genlayer.com/tx/0xf238484edeaf7613952b508e4f3e428c7ac5cc8666116eb4fbc918f9ca56c8a7) | Finalized, 3 of 5 agree, none against | record `1`, 22 observations, mean `11518`, `BELOW_LIMIT` |
| `record` USD, June 2026, limit `11500` | [`0x63a35316...db99b71cc`](https://explorer-studio.genlayer.com/tx/0x63a353161497609773111f2e8123efd708c708c94da64502f8402b7db99b71cc) | Finalized, 4 of 5 agree, none against | record `2`, same aggregates, `AT_OR_ABOVE_LIMIT` |
| `record` GBP, January to June 2026, limit `8700` | [`0x73414fb7...44cf2f3cf3`](https://explorer-studio.genlayer.com/tx/0x73414fb74d02d7c42f52ce6228622a016a753f8cfb7e0641d9a28344cf2f3cf3) | Finalized, 3 of 5 agree, none against | record `3`, 125 observations, mean `8672`, `BELOW_LIMIT` |

The first two are the same window under two limits. Both stored `observed_days` 22, `first_day` 2026-06-01, `last_day` 2026-06-30, `min_1e4` 11340, `max_1e4` 11649 and `mean_1e4` 11518. The only difference between the two records is `limit_1e4` and the verdict, which is what a verdict derived from stored integers looks like rather than a verdict derived from a model's reading of a webpage.

The third record is a half year, which starts on 2026-01-01 and reports `first_day` 2026-01-02 because the publisher had no observation on the first working day of that year. The contract stores the first day it actually read instead of the first day it was asked for, so a window with a gap at the edge cannot look complete.

## Deploy and call

1. In [Studio](https://studio.genlayer.com), paste `contracts/fx_window_witness.py` and deploy with `Normal (Full Consensus)`.
2. Call `record` with `USD`, `2026-06-01`, `2026-06-30`, `11600`. It returns `1` after roughly 20 to 60 seconds.
3. Call `record` again with the same window and `11500`. It returns `2` and flips the verdict.
4. Read `get_record("1")`, `count()`, or `get_key(0)`.

| Argument | Rule |
| --- | --- |
| `currency` | One of 24 codes in the contract, uppercase: USD, GBP, JPY, CHF, PLN, CZK, HUF, SEK, DKK, NOK, CAD, AUD, CNY, TRY, RON, ILS, INR, KRW, MXN, BRL, ZAR, SGD, HKD, NZD |
| `start_day`, `end_day` | `YYYY-MM-DD`, a real calendar day, year 1999 or later, end later than start, at most 370 days apart |
| `limit_1e4` | A whole number from 1 to 10000000, in units of one ten-thousandth. `11600` means `1.1600` |

The limit is passed in ten-thousandths because the series is read in ten-thousandths, so the comparison happens between two integers and never between two decimals.

## Tests

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/direct -q
```

30 direct mode tests, all passing on the code that is deployed. They cover the full month aggregate, the same window under two limits, a limit exactly equal to the mean, a limit one unit above it, duplicate rejection, a second currency, nine input validations, the window length cap and a window of exactly the cap, too few observations, a short window that must ignore the rest of the reply, rows with an empty value, a leap day inside the window, three digit and five digit rates, an error status, a reply without the value column, a reply without rows, a malformed rate, a rate with too many decimals, the three views, and unknown record ids.

Two of those tests existed because the code was wrong first. A randomised comparison against Python's own calendar found that the day counter skipped the leap days of whole years, which would have measured a 370 day window with 4 days of error. A live call to the pound series found that the publisher sometimes prints five decimals, which the first reader refused. Both are fixed and both are covered by tests.

Direct mode replaces the data host with a captured CSV body. It proves the parsing, the arithmetic and the validator rule, not that five validators agree. The live table above is the evidence for the network side.

## What this does not prove

- The contract reads one publisher. If the European Central Bank serves a wrong rate to every validator, the record preserves the wrong rate faithfully. A second source would be the natural next step and is not implemented.
- The stored numbers are rounded to four decimals. For series printed with five decimals the fourth decimal is rounded half up, so a record holds the rounded series, not the exact published digits.
- There is no recheck method. A record is a statement about the day it was written, and if the publisher were to change a published value later, older records would keep the old numbers silently.
- The five observation floor is a guard against thin windows, not a proof that the window is representative. A record can be honest about a badly chosen month.
- Weekends and holidays are whatever the publisher skipped. The contract does not own a trading calendar and does not fill gaps.
- The window cap of 370 days keeps one call inside the reply size the contract will read. Longer horizons have to be recorded as several windows and combined by the caller.
- It is not a settlement engine. It records an average and a verdict; moving money on that verdict is a different contract.
- The CSV is not signed. Trust in the host rests on TLS and on the domain in the source string.
- The verdict says whether the mean reached the limit. It says nothing about whether that limit was fair, and a caller who keeps re-recording the same window with new limits is visible in the record keys.

More detail, including what the consensus rule cannot catch, is in [docs/CONSENSUS.md](docs/CONSENSUS.md).

## Layout

```
contracts/fx_window_witness.py   the contract, one file, only json imported
tests/direct/                    30 direct mode tests
docs/CONSENSUS.md                consensus rule, threat table, and its limits
requirements-dev.txt             pinned test toolchain
```

## Data

The source is the European Central Bank Data Portal at `data-api.ecb.europa.eu`, reading the series `EXR/D.<CURRENCY>.EUR.SP00.A` with `startPeriod`, `endPeriod` and `format=csvdata`. That series is the daily euro foreign exchange reference rate published around 16:00 CET on each working day. The reply is a CSV with one header row and one row per working day; the contract reads `TIME_PERIOD` and `OBS_VALUE` and ignores the other columns. The June 2026 window holds 22 rows. The portal is free to read and needs no key.

MIT licensed.
