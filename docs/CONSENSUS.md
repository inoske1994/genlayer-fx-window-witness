# Consensus

This document explains what validators check, why the rule is shaped this way, and what it cannot catch.

## One rule, on every write

The contract has a single write method. `record` fetches one CSV document, keeps the rows inside the window the caller fixed, turns each rate into an integer, and stores nine derived values plus the source name. The leader returns a JSON object. The validator repeats the entire computation from its own fetch and compares:

```python
return proposed == checked
```

That equality covers `currency`, `start_day`, `end_day`, `observed_days`, `first_day`, `last_day`, `min_1e4`, `max_1e4`, `mean_1e4`, `limit_1e4`, `verdict` and `source`. No field is decided by the leader alone, and nothing is merged across nodes. State is written only after `run_nondet` returns, so a disagreement leaves no record behind.

The caller's inputs are validated before the non deterministic block runs, and the record key is derived from them, not from anything the leader returns. A leader cannot change which window it was asked about.

## Integer arithmetic as a determinism boundary

The reply is text, and text has to become a number before it can be averaged. That step is where floating point would normally enter, and it is the step that is handled most carefully here.

`_to_1e4` never creates a float. It splits the published string at the decimal point, pads or trims the fraction, and builds an integer in units of one ten-thousandth. Because some series are printed with five decimals, the reader accepts up to six decimals and rounds half up to four:

```python
read = int(whole) * 1000000 + int(padding[0:MAX_READ_DIGITS])
return (read + 50) // 100
```

Both integer divisions are exact: `//` floors, and the `+ 50` before it is the half-up carry. The mean is then the integer sum divided by the count, which floors by definition. Two nodes reading the same CSV arrive at the same integers because there is no order of operations left to disagree about.

The comparison against the limit is also integer against integer, which is why the limit is passed in ten-thousandths rather than as a decimal.

## Why there is no model

The question this contract answers is an arithmetic question about a published series. A language model reading a CSV table would add a source of disagreement between nodes and would paraphrase a number instead of computing it. The interesting part is agreeing on one simultaneous read of a public series and on the arithmetic applied to it, which is what GenLayer provides.

## Determinism boundaries

| Value | Deterministic | Under consensus |
| --- | --- | --- |
| the CSV response | no | yes, through equality of every derived field |
| the rows inside the window | given the response and the caller's dates | yes |
| `min_1e4`, `max_1e4`, `mean_1e4` | yes, integer arithmetic | yes |
| `observed_days`, `first_day`, `last_day` | yes, counting and string comparison | yes |
| `AT_OR_ABOVE_LIMIT` and `BELOW_LIMIT` | yes, integer comparison | yes |
| `source` | yes, built from the validated currency | yes |
| caller inputs | yes, validated before any fetch | yes, part of the record key |

Dates compare as `YYYY-MM-DD` strings, which is the same order as the calendar because the format is fixed and zero padded. Window length is measured with a day counter that was checked against a calendar for 20000 dates.

## What this rule stops

| Attempted by a leader | Stopped by |
| --- | --- |
| Report a mean the series did not support | full equality against the validator's own computation |
| Report a mean from a differently chosen window | the window comes from the caller's arguments, not from the leader |
| Drop an unfavourable observation | the observation count is part of the comparison |
| Report a minimum or maximum that hides a spike | both are recomputed and compared |
| Flip the verdict while keeping the aggregate | the verdict is recomputed from the compared mean |
| Claim the first or last day of a different window | both are recomputed and compared |
| Swap the source series, for example claim another currency | `source` is part of the comparison |
| Write anything when validators disagree | state is written only after `run_nondet` returns |

## What it cannot catch

One publisher is trusted. Every node reads `data-api.ecb.europa.eu`. If that host serves a wrong rate consistently, the record preserves the wrong rate faithfully, and consensus adds no protection, because consensus here means agreement on what the publisher said, not agreement on what the rate should have been. Reaching the same number from a second independent source would close that gap and is not implemented.

Rounding is a lossy, documented step. A record holds the series rounded to four decimals, so it is not a byte copy of what the publisher printed. The rule is deterministic and every node applies it, but a reader who needs the exact published digits has to go back to the publisher.

There is no revision detection. The contract has no recheck method, so a record is a statement about the moment it was written. If the publisher were to change a published value afterwards, the older record would keep the old numbers without flagging anything.

The window is the caller's choice, and the contract cannot judge it. A record can be honest and still useless, for example a two week window chosen because it sits below a limit. What the record does provide is that the choice is visible: the window and the limit are in the record key, and the same window under two limits appears twice rather than being quietly overwritten.

Thin windows are bounded, not prevented. A window with fewer than five published observations reverts, and a window longer than 370 days is refused, but a five day window with five observations is accepted and is not an average anyone should settle on without reading the observation count.

Timing is not protected. The daily reference rate is published around 16:00 CET on working days, and the contract does not model that schedule. It reads whatever the publisher has when the transaction runs, and stores the last day it actually found, which is why a window that starts on a holiday reports a later `first_day` instead of failing.

Host trust rests on TLS. The CSV is not signed, and the contract does not check a signature. The `source` string records which series was read, not that a particular server answered.

Policy is outside the contract. `AT_OR_ABOVE_LIMIT` is a fact about a mean and a limit. Whether it should settle a payment, block a trade, or trigger nothing at all belongs to whatever reads the record.

## Why exact equality and not a tolerance

A tolerance would look reasonable for a number that comes back as a decimal, and it is exactly the wrong shape here. Every value in the comparison is an integer both nodes can compute exactly from the same text, so a tolerance would only allow the leader to be approximately right, and the stored record would no longer be reproducible from the reply. Where rounding is unavoidable it happens once, in a documented rule applied identically by every node, before anything is compared.
