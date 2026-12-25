# Design decisions: what the driver decides and why

As of 2026-12-25. The driver is the **first** level of protection. The BMS disconnect by themselves on errors, but much
later, and behind each BMS there is a circuit breaker.

The three packs are called `Alt LF304` (old), `Neu MB31` (new) and `Neu LF304` (new). These German labels are part of
the D-Bus paths that Home Assistant reads.

The origin of every number is given in the "Basis" column:

- **measured**: determined at the installation
- **calculated**: derived from measurements or cable data
- **datasheet**: stated by the cell manufacturer
- **decided**: decision of the operator
- **adopted**: setting of the replaced driver `dbus-serialbattery`, not derived again
- **chosen**: reasonable starting value without a measurement of our own

## Structure

| Layer | Modules | Rule |
|---|---|---|
| Protocol | `read_request`, `telegram`, `measurement`, `packs` | Bytes become readings. The driver only reads |
| Battery logic | `situation`, `smoothing`, `current_shares`, `current_map`, `charge_map`, `discharge_map`, `current_limits`, `voltage`, `state_of_charge`, `battery` | No input or output. The time is passed in, so that tests can play hours in milliseconds |
| Venus | `dbus_values`, `venus` | `dbus_values` only translates, `venus` talks to the D-Bus |
| Execution | `polling`, `__main__` | One thread per USB adapter, so that a hanging one does not hold up the others |

How the modules work together is shown in [the README next to the source code](../src/venus_jk_battery/README.md).

## A pack does not respond

A telegram counts completely or not at all. If a field is missing or a value is impossible, the pack counts as silent.
Nobody would notice if single old values were reused.

| Situation | Charging | Discharging | Basis |
|---|---|---|---|
| silent, carries current or unclear | half the limit, 0 A after 1 h | allowed | decided |
| silent and proven to carry no current | normal with the remaining packs | normal with the remaining packs | decided |
| all silent | 0 A at once | last limit, 0 A after 5 min | decided |

- **Silent after 5 s** (chosen): five missed polls. A single disturbance changes nothing, and an outdated pack voltage
  distorts the charge voltage only briefly (see below).
- **Current or not?** The current at the MultiPlus is compared with the sum of the visible packs, after 60 s and
  smoothed. From a difference of 3 A on, the silent pack carries current. It only counts as carrying none if at least
  25 A flow in total and the difference still stays smaller. Measured over three hours, from discharging with 35 A to
  charging with 15 A: on average both measurements differ by less than 1 A, during fast changes briefly by up to 19 A,
  smoothed by up to 2.1 A.
- **Why 25 A** (calculated): a pack never carried less than 30 % of the current, which is 7.5 A at 25 A. Even if the
  measurements were twice as far apart as measured so far (4.2 A), 3.3 A remain, which is more than the threshold of
  3 A. At 15 A it would be only 0.3 A, and a large load step would make a connected pack look disconnected.
- **When in doubt, connected** (chosen): no verdict is possible when idle. A broken adapter is more likely than a pack
  that switched off, and the assumption leads to the lower charge limit.
- **Substitute values**: the worst visible pack stands in for the silent one, calculated with the silent pack's own
  datasheet. The packs stand together and are wired in parallel.

**Example from 2026-12-24:** two data connectors were unplugged for two hours, the packs themselves kept running. After
30 minutes the replaced driver took two of its three batteries off the bus, including the one that Venus relied on.
Venus then blocked charging and discharging until the connectors were back in place. In this case the new driver keeps
discharging with at most 150 A and charges with half the limit for another hour.

## Current limit per pack

| Case | Limit | Basis |
|---|---|---|
| Normal | 135 A | The BMS switch off at 150 A, after 30 s of charging or 300 s of discharging. 10 % distance, decided |
| A pack with its own connection to the busbar is switched off | 100 A | calculated and decided, see below |
| Two packs are silent | 100 A | chosen, see below |
| The middle pack is switched off | 135 A | calculated: only 33 A then flow through the link cables |
| All together | 300 A | adopted |

### Why 100 A when a pack at the busbar fails

Three packs are wired in parallel. Two have their own cable to the busbar. The third sits in the middle and is only
connected to the terminals of the other two through short pack link cables (4 AWG, about 21 mm²):

```text
                    Busbar
           50 mm² |         | 25 mm²
   Plus:   Pack 2 +--- + ---+ Pack 1
                  Pack 3 (4 AWG)
   Minus:  Pack 2 +--- - ---+ Pack 1
           25 mm² |         | 50 mm²
```

Pack 1 is Alt LF304, pack 2 Neu MB31, pack 3 Neu LF304. This assignment was inferred from voltage measurements and not
checked at the cables.

- "Switched off" means: the pack disconnects **internally**, through its BMS or its circuit breaker. Its terminals and
  cables remain part of the network.
- In normal operation each pack feeds into its own terminals. The link cables then carry only part of the current of the
  middle pack.
- If pack 1 or 2 drops out, the current has to spread anew. It prefers the 50 mm² cable, which on one side is attached
  to the terminals of the switched-off pack. There, nearly all the current of the middle pack runs through one link
  cable, plus part of the neighbouring pack's current.

Calculated from cable lengths, cross-sections and 0.2 mΩ contact resistance per cable:

| State | Current per pack | 50 mm² | 25 mm² | 4 AWG |
|---|---|---|---|---|
| all packs, 300 A | 100 A | 188 A | 114 A | 88 A |
| pack 1 or 2 off | 135 A | 192 A | 125 A | **145 A** |
| pack 1 or 2 off | 100 A | 142 A | 93 A | **107 A** |
| pack 3 off | 135 A | 168 A | 102 A | 33 A |

**No circuit breaker protects these link cables.** The breakers sit inside the packs, behind the terminals, and only
trip above 200 A. The link cable could be permanently overloaded with 145 A without anything switching off. That is why
the driver limits the current.

**The yardstick is a conductor temperature of 60 °C in air of 30 °C** (chosen, the operator wants to stay well below the
limit of the cable). The insulation of the link cables withstands 200 °C, but it is not the weakest link: the cable lugs
conduct the heat into the pack terminals and the circuit breaker behind them, and a warm breaker trips earlier.

Calculated for a single cable in still air (convection and radiation, outer diameter 9.5 to 12 mm):

| Current in the link cable | Conductor in 20 °C air | in 30 °C air | in 40 °C air |
|---|---|---|---|
| 88 A (normal operation with 300 A) | about 40 °C | about 50 °C | about 60 °C |
| **107 A** | 47 to 49 °C | **57 to 59 °C** | 67 to 69 °C |
| 145 A | 70 to 73 °C | 80 to 83 °C | 90 to 93 °C |

In 30 °C air, 60 °C are reached at 109 to 112 A, so 100 A per pack fit. With the same assumptions the supply cables also
reach at most about 60 °C in normal operation with 300 A. Bad contacts at the cable lugs are not included and can only be
found by measuring under load. The price of the limit is small: two packs together still deliver about 170 to 200 A.

The rule applies separately to charging and discharging, because a BMS can also block just one direction. For a silent
pack it only takes effect once the pack is proven to carry no current, which takes about a minute with at least 25 A. The
cable does not get hot that fast, its calculated time constant is about 9 minutes.

**Two silent packs:** only their common current is known. If one of them has also switched off internally, nobody
notices, and the link cable would get 145 A. The 100 A therefore apply as a precaution. `tests/test_cable_currents.py`
drives every combination of silent and switched-off packs to its limit and recalculates the cable currents.

## From the pack to the whole battery

Venus knows only one limit for all packs. It is the total current at which the **first** pack reaches its own limit:
`min(limit of the pack / share of the pack)`. Dividing by three would be wrong, because the current is shared unevenly:

| Situation (measured) | Neu MB31 | Alt LF304 | Neu LF304 |
|---|---|---|---|
| Charging above 80 A | 35 % | 33 % | 33 % |
| Discharging with 30 to 80 A | 39 % | 30 % | 31 % |

While charging, Neu LF304 carries about 41 % from 90 to 96 % state of charge and about 47 % above that.

- The driver measures the shares continuously once at least 20 A flow, smoothed over 30 s (chosen).
- Until 60 s have been measured, the equal share plus a surcharge of 20 % applies (chosen).
- After a pause below 20 A, new values only count with the time for which they were measured. At first, the first value
  after the pause displaced the whole measurement. During a load step that value is skewed, because the packs do not
  respond at the same moment: on 2026-12-25 this made the discharge limit drop briefly from 300 to 248 A.
- A measurement stays valid for at most one hour (chosen), because the sharing depends on the state of charge.
- If the set of packs that carry current changes, the measurement starts over.
- Silent packs count as one group. Their current is the difference between the MultiPlus and the visible packs. Together
  they only get the limit of **one** pack, because possibly only one of them still carries current.

If a BMS blocks charging, the remaining packs keep charging. The replaced driver reported 0 A for that pack.

## Charge map and discharge map

| Cell | Source | Charging | Discharging | Quantity |
|---|---|---|---|---|
| LF304 | EVE PBRI-LF304-D06-01, version E | table 9 | table 12 | C-rate by temperature and state of charge |
| MB31 | EVE PBRI-MB31-D06-01, version A | table 5 | table 7 | power by temperature, for every state of charge |

The same rules apply to both directions:

- **20 % margin** (decided) for errors in state of charge, temperature and sharing.
- **Checked on 2026-12-25:** all tables match the datasheets value by value.
- **Interpolated** (decided). Before, the stricter neighbouring row applied. At 20 °C and above 90 % state of charge that
  was the 10 °C row, which made the charge limit drop from 210 to 88 A for no reason.
- **The "100 %" column is left out on purpose.** It forbids charging. If a BMS reports 100 % too early, the installation
  would never reach the real full charge that recalibrates the state of charge. The charge voltage decides when charging
  ends.
- **Worst sensor:** cold and heat both limit the current, so the smallest current of both sensors counts.
- **Truncated degrees** (measured): 18.7 °C arrives as 18. The driver calculates with both ends, here 18 and 19 °C. At a
  displayed 0 °C the cell may be just below zero, and MB31 must not charge then.

**Discharging in the cold:** until 2026-12-25 the curve of the replaced driver applied. It lowered the limit below 10 °C
and blocked discharging completely at 0 °C. The datasheets still allow 1 C (LF304, from 20 % state of charge) and 0.5 P
(MB31) at 0 °C, which is at least 120 A per pack even with the 20 % margin. Below 10 % state of charge LF304 may deliver
less, at 5 % and 25 °C still 92 A. The "0 %" column is left out for the same reason as the "100 %" column for charging: a
miscounted state of charge must not block the battery. The cell voltage decides when discharging ends.

As a result, Neu MB31 may only deliver about 121 instead of 135 A even when warm. With a share of 39 %, 300 A still
remain for the whole battery.

## Cell voltage and temperature

| Rule | Values | Basis |
|---|---|---|
| Charging by highest cell | full up to 3.45 V, 5 % at 3.50 V, 0 A from 3.55 V | adopted |
| Discharging by lowest cell | full from 3.13 V, 6 % at 3.12 V, 0 A at 3.00 V and below | adopted |
| Discharging in heat | full up to 40 °C, 0 A from 50 °C, linear in between | adopted, stricter than the datasheet |

Limits fall at once and rise by at most 3 A/s, the charge voltage by 0.01 V/s (chosen). Otherwise the control loop
oscillates: less current lowers the cell voltage, which releases more current, and the cell voltage rises again.

## Charge voltage

At most 55.2 V, which is 3.45 V per cell (decided). That is only true on average, though. If the highest cell is ahead of
the mean of its pack, the charge voltage drops far enough for this cell to end at 3.45 V. Example: a lead of 5 mV gives
55.12 V. It never goes below 53.2 V, the previous float voltage.

## Reported voltage

With DVCC and Shared Voltage Sense, Venus uses this voltage to compensate the cable loss. If it is too **low**, Venus
raises the charge voltage. The danger is therefore a frozen value that is too small. This leads to the following rules
(decided):

1. If all three packs respond, the pack with the highest voltage counts.
2. If one is missing, the voltage of the MultiPlus counts, but never less than the highest visible pack. While charging,
   the MultiPlus always shows more than the packs (measured up to 0.41 V at 135 A), while discharging it shows less.
3. The same applies from a difference of 0.6 V on, because no cable loss explains that much.

## State of charge

Mean weighted by capacity. A silent pack gets the mean change of the visible packs, so that the value does not jump when
a pack falls silent. Packs proven to be disconnected do not count, not even in the capacity.

## Crash

Unexpected errors end the whole process, and the service manager of Venus restarts it. Carrying on would be worse: the
battery would stay on the bus with frozen values. The driver only registers once a pack has responded.

If the driver hangs without crashing, the kernel ends it after 15 s (`signal.alarm`, chosen).

The driver does not query any devices on the network. The replaced one fetched two values from Home Assistant in every
poll, without a time limit. On 2026-12-24, when an IPv6 address changed, all three polls stood still twice, for 11 s and
20 s, very probably for this reason. If Home Assistant needs to set limits, it sets them directly in Venus.

## Which failures are tested

| Failure | Test |
|---|---|
| One or two packs fall silent and return | `tests/integration`, `tests/test_battery.py` |
| USB adapter unplugged and plugged in again, adapters swapped | `tests/integration` |
| Response truncated, corrupted, noise, too late | `tests/integration`, `tests/test_telegram.py` |
| MultiPlus service vanishes | `tests/integration` |
| Driver killed and restarted, D-Bus killed or hanging | `tests/integration` |
| Every combination of silent and switched-off packs at the current limit | `tests/test_cable_currents.py` |

For this, `tests/integration` starts the real driver on simulated ports and a D-Bus of its own, also in GitHub Actions.
Real USB adapters and the behaviour of Venus itself are not covered.

## Still open

- **Feedback with Shared Voltage Sense:** if the MultiPlus shows the reported voltage instead of its own once this is
  switched on, rule 2 would confirm itself. This has to be settled before switching on DVCC.
- **Behaviour of Venus with DVCC** when the driver vanishes completely.
