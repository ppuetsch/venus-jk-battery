# How the driver works

Three JK BMS go in, one battery comes out. The driver polls each BMS once per second, decides how much current the whole
battery may take, and publishes the result on the D-Bus of Venus OS. It only reads from the BMS and never writes to them.

```mermaid
flowchart TB
    bms["3 JK BMS on USB adapters"]
    mailbox[("<b>Mailbox</b><br>latest Measurement<br>of each pack")]
    multiplus["MultiPlus"]
    consumers["Venus OS and Home Assistant"]

    subgraph threads["One thread per adapter"]
        direction LR
        polling["<b>polling</b><br>asks every second"]
        protocol["<b>read_request<br>telegram<br>measurement</b><br>check and decode"]
        identify["<b>packs</b><br>which pack is this?"]
        polling --> protocol --> identify
    end

    subgraph tick["Main thread, one tick per second"]
        direction LR
        situation["<b>situation</b><br>who is visible, silent<br>or disconnected?"]
        limits["<b>current_limits</b><br>charge and<br>discharge limit"]
        voltage["<b>voltage</b><br>reported voltage,<br>charge voltage"]
        soc["<b>state_of_charge</b><br>weighted<br>by capacity"]
        battery["<b>battery</b><br>combined<br>BatteryState"]
        values["<b>dbus_values</b><br>D-Bus paths"]
        situation --> limits & voltage & soc --> battery --> values
    end

    bms <--> threads
    threads --> mailbox
    mailbox --> tick
    multiplus -- "<b>venus</b> reads voltage and current" --> tick
    tick -- "<b>venus</b> publishes one battery" --> consumers
```

## One tick

`__main__.py` starts the threads and calls `Driver.tick()` every second:

1. **Collect** the latest measurement of each pack from the mailbox, and voltage and current from the MultiPlus.
2. **Assess** who is there. A pack without a response for more than 5 seconds is *silent*. It counts as *disconnected*
   only once the MultiPlus current proves that it carries none. All further rules build on this `Situation`.
3. **Decide** limits, voltages and state of charge.
4. **Publish** the `BatteryState`. The D-Bus paths are always the same, unknown values are empty.

## How the current limit is found

```mermaid
flowchart LR
    maps["<b>charge_map, discharge_map</b><br>datasheet tables<br>(calculated by current_map)"]
    cell["Limit per pack<br>datasheet, cell voltage,<br>heat, cables"]
    shares["<b>current_shares</b><br>measures how the packs<br>share the current"]
    total["Limit of the battery<br>the first pack reaches<br>its own limit"]

    maps --> cell --> total
    shares --> total
```

The packs do not share the current evenly. The battery limit is therefore the smallest value of
`limit of the pack / share of the pack`, not three times the limit of one pack.

## When something fails

| Failure | Reaction |
|---|---|
| Damaged or implausible telegram | It is dropped as a whole, single old values are never reused |
| One adapter hangs or is unplugged | Only its own thread waits, the other packs keep reporting |
| Unexpected error | The process ends, and the service manager of Venus restarts it |
| The driver hangs | The kernel ends it after 15 seconds (`signal.alarm`) |

The battery would otherwise stay on the bus with frozen values, which is worse than no battery at all.

## Where to change what

| Change | Module |
|---|---|
| Packs, capacities, cell types | `packs.py` |
| Current limits and derating | `current_limits.py` |
| Datasheet tables | `charge_map.py`, `discharge_map.py` |
| Charge voltage | `voltage.py` |
| When a pack counts as silent or disconnected | `situation.py` |
| Smoothing and slow rise | `smoothing.py`, constants in `battery.py` |
| Published D-Bus paths | `dbus_values.py` |

Everything between `situation` and `dbus_values` works without input or output and gets the time passed in. That is why
the tests can play hours in milliseconds.

The reasons for all numbers are in [docs/design_decisions.md](../../docs/design_decisions.md), the protocol is described
in [docs/protocol.md](../../docs/protocol.md).
